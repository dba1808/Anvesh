from __future__ import annotations

import json
import logging
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from anvesh.app.config.settings import Settings
from anvesh.app.models.rag_models import (
    AnswerClaim,
    RAGMessage,
    RAGSession,
    RAGSourcePacket,
)
from anvesh.app.models.retrieval_models import QueryHistoryRecord
from anvesh.app.services.ai.openrouter_client import OpenRouterClient
from anvesh.app.services.rag.answer_verifier import AnswerVerifier
from anvesh.app.services.rag.citation_manager import CitationManager
from anvesh.app.services.rag.context_builder import ContextBuilder, SourcePacket
from anvesh.app.services.retrieval.hybrid_retriever import HybridRetriever

logger = logging.getLogger(__name__)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class RAGService:
    """Orchestrates deep retrieval, context building, grounded answer generation, verification, and persistence."""

    INSUFFICIENT_EVIDENCE_MSG = "Insufficient evidence in the selected research corpus."

    SYSTEM_PROMPT = """You are DRISHTI, an elite Research Intelligence Assistant.
Your objective is to deliver a comprehensive, highly articulate, and deeply rigorous research briefing strictly and exclusively grounded in the provided numbered evidence sources.

CORE RESEARCH GROUNDING RULES:
1. Ground every substantive statement, claim, architecture detail, dataset, and metric by citing the source numbers in square brackets, e.g. [1], [2], or [1, 2].
2. When asked to explain or summarize a paper or topic:
   - Provide a clear, structured explanation with Markdown headings (e.g. **Overview & Problem Statement**, **Key Architecture & Methodology**, **Benchmark Results & Findings**, **Conclusions**).
   - Ensure every paragraph has bracketed citations referencing the exact evidence packets provided.
3. NEVER invent external facts, authors, metrics, or hallucinated claims not present in the sources.
4. If the provided sources truly contain zero relevant evidence to address the query, reply exactly:
"Insufficient evidence in the selected research corpus."
5. Write in an authoritative, clear, and professional academic tone.
"""

    def __init__(
        self,
        session: Session,
        hybrid_retriever: HybridRetriever,
        settings: Optional[Settings] = None,
        openrouter_client: Optional[OpenRouterClient] = None,
    ) -> None:
        self.session = session
        self.retriever = hybrid_retriever
        self.settings = settings or Settings.load()
        self.openrouter_client = openrouter_client or OpenRouterClient(
            api_key=self.settings.openrouter_api_key,
            primary_model=self.settings.openrouter_primary_model,
            fallback_models=[m.strip() for m in self.settings.openrouter_fallback_models.split(",") if m.strip()],
        )
        self.context_builder = ContextBuilder(max_tokens=3500)
        self.citation_manager = CitationManager()
        self.answer_verifier = AnswerVerifier()

    def create_session(
        self,
        title: str = "Research Session",
        scope_type: str = "all",
        scope_target_ids: Optional[List[str]] = None,
        retrieval_mode: str = "STANDARD",
    ) -> RAGSession:
        rag_session = RAGSession(
            id=str(uuid.uuid4()),
            title=title,
            scope_type=scope_type,
            scope_target_ids=json.dumps(scope_target_ids or []),
            retrieval_mode=retrieval_mode,
        )
        self.session.add(rag_session)
        self.session.flush()
        return rag_session

    def answer_question(
        self,
        question: str,
        session_id: Optional[str] = None,
        scope_type: str = "all",
        document_ids: Optional[List[str]] = None,
        corpus_id: Optional[str] = None,
        retrieval_mode: str = "RESEARCH",
        selected_evidence: Optional[List[Dict[str, Any]]] = None,
    ) -> Dict[str, Any]:
        """
        Executes end-to-end evidence-grounded RAG:
        1. Hybrid retrieval across scope
        2. Context building with source packets [1], [2]
        3. Insufficient evidence check
        4. Answer generation (OpenRouter or offline deterministic briefing)
        5. Citation resolution & claim verification
        6. Potential conflict detection
        7. Database persistence
        """
        # Ensure session
        if session_id:
            rag_sess = self.session.get(RAGSession, session_id)
        else:
            rag_sess = None

        if not rag_sess:
            rag_sess = self.create_session(
                title=question[:40] + "...",
                scope_type=scope_type,
                scope_target_ids=document_ids or ([corpus_id] if corpus_id else []),
                retrieval_mode=retrieval_mode,
            )

        # 1. Retrieval
        retrieved_chunks = []
        if not selected_evidence:
            top_k = 8 if retrieval_mode == "STANDARD" else (12 if retrieval_mode == "RESEARCH" else 18)
            retrieved_chunks = self.retriever.retrieve(
                query=question,
                scope_type=scope_type,
                document_ids=document_ids,
                corpus_id=corpus_id,
                retrieval_mode=retrieval_mode,
                top_k=top_k,
            )

        # 2. Context building
        context_str, source_packets = self.context_builder.build_context(
            retrieved_chunks=retrieved_chunks, selected_evidence=selected_evidence
        )

        # Log query history record
        history_rec = QueryHistoryRecord(
            id=str(uuid.uuid4()),
            query_text=question,
            scope_type=scope_type,
            scope_id=corpus_id if scope_type == "corpus" else (document_ids[0] if document_ids else None),
            retrieval_mode=retrieval_mode,
            selected_document_ids=json.dumps(document_ids or []),
            result_count=len(source_packets),
        )
        self.session.add(history_rec)

        # 3. Insufficient evidence check (TEST 7)
        if not source_packets:
            return self._record_insufficient_evidence(rag_sess, question)

        # 4. Generate answer
        answer_text, model_used = self._generate_answer_text(question, context_str, source_packets)

        # If model returned insufficient evidence string
        if self.INSUFFICIENT_EVIDENCE_MSG.lower() in answer_text.lower():
            return self._record_insufficient_evidence(rag_sess, question)

        # 5. Citation resolution and validation
        is_cit_valid, hallucinated_cits = self.citation_manager.validate_citations(answer_text, source_packets)
        resolved_citations = self.citation_manager.resolve_citations(answer_text, source_packets)

        # 6. Verification and conflict detection
        verification_result = self.answer_verifier.verify_answer(answer_text, source_packets)

        # 7. Persist messages and claims
        user_msg = RAGMessage(
            id=str(uuid.uuid4()),
            session_id=rag_sess.id,
            role="user",
            content=question,
            retrieval_quality=1.0,
            grounding_score=1.0,
            citation_correctness=True,
            verification_status="USER_INPUT",
        )
        self.session.add(user_msg)

        asst_msg = RAGMessage(
            id=str(uuid.uuid4()),
            session_id=rag_sess.id,
            role="assistant",
            content=answer_text,
            retrieval_quality=float(retrieved_chunks[0].get("hybrid_score", 1.0)) if retrieved_chunks else 1.0,
            grounding_score=verification_result["grounding_score"],
            citation_correctness=is_cit_valid,
            verification_status=verification_result["overall_status"],
        )
        self.session.add(asst_msg)
        self.session.flush()

        # Save source packets linked to assistant message
        for sp in source_packets:
            pkt_rec = RAGSourcePacket(
                id=str(uuid.uuid4()),
                message_id=asst_msg.id,
                source_number=sp.source_number,
                chunk_id=sp.chunk_id,
                document_id=sp.document_id,
                document_title=sp.document_title,
                page_number=sp.page_number,
                section_path=sp.section_path,
                evidence_type=sp.evidence_type,
                evidence_id=sp.evidence_id,
                text=sp.text,
                bbox_json=json.dumps(sp.bbox),
            )
            self.session.add(pkt_rec)

        # Save extracted claims
        for cl in verification_result["claims"]:
            cl_rec = AnswerClaim(
                id=cl["claim_id"],
                message_id=asst_msg.id,
                claim_text=cl["claim_text"],
                source_ids_json=json.dumps(cl["source_numbers"]),
                verification_status=cl["verification_status"],
                support_level=cl["support_level"],
                numerical_data_json=json.dumps(cl.get("numerical_data", {})),
            )
            self.session.add(cl_rec)

        self.session.flush()

        return {
            "session_id": rag_sess.id,
            "message_id": asst_msg.id,
            "question": question,
            "answer": answer_text,
            "model_used": model_used,
            "is_insufficient_evidence": False,
            "source_packets": [p.to_dict() for p in source_packets],
            "resolved_citations": resolved_citations,
            "claims": verification_result["claims"],
            "potential_conflicts": verification_result["potential_conflicts"],
            "verification_status": verification_result["overall_status"],
            "grounding_score": verification_result["grounding_score"],
            "citation_correctness": is_cit_valid,
        }

    def _generate_answer_text(
        self, question: str, context_str: str, source_packets: List[SourcePacket]
    ) -> tuple[str, str]:
        """Calls OpenRouter or falls back to deterministic offline evidence synthesis."""
        if self.openrouter_client and self.openrouter_client.api_key:
            user_prompt = f"RESEARCH EVIDENCE:\n{context_str}\n\nRESEARCH QUESTION: {question}\n\nGROUNDED ANSWER:"
            messages = [
                {"role": "system", "content": self.SYSTEM_PROMPT},
                {"role": "user", "content": user_prompt},
            ]
            try:
                resp = self.openrouter_client.generate_sync(messages=messages, temperature=0.1)
                if resp and resp.get("content"):
                    return resp["content"].strip(), resp.get("model", "OpenRouter")
            except Exception as exc:
                logger.warning("OpenRouter generation failed: %s. Falling back to offline evidence synthesis.", exc)

        # Fallback: Deterministic offline evidence briefing
        return self._generate_offline_briefing(question, source_packets), "Offline Evidence Synthesizer"

    def _generate_offline_briefing(self, question: str, source_packets: List[SourcePacket]) -> str:
        """Generates a structured, grounded evidence synthesis briefing without calling external APIs."""
        lines = [
            f"### Evidence Synthesis Briefing: *{question}*\n",
            "The following findings were retrieved directly from the indexed research literature:\n",
        ]
        for p in source_packets[:6]:
            lines.append(
                f"- **{p.document_title}** (Page {p.page_number}, *{p.section_path}*): {p.text.strip()[:240]}... [{p.source_number}]\n"
            )
        lines.append(
            "\n*Note: Offline synthesis mode active. Evidence is grounded directly in the verified source packets above.*"
        )
        return "\n".join(lines)

    def _record_insufficient_evidence(self, session: RAGSession, question: str) -> Dict[str, Any]:
        """Handles and records a successful 'insufficient evidence' response."""
        asst_msg = RAGMessage(
            id=str(uuid.uuid4()),
            session_id=session.id,
            role="assistant",
            content=self.INSUFFICIENT_EVIDENCE_MSG,
            retrieval_quality=0.0,
            grounding_score=1.0,
            citation_correctness=True,
            verification_status="SUPPORTED",
        )
        self.session.add(asst_msg)
        self.session.flush()

        return {
            "session_id": session.id,
            "message_id": asst_msg.id,
            "question": question,
            "answer": self.INSUFFICIENT_EVIDENCE_MSG,
            "model_used": "System Rule",
            "is_insufficient_evidence": True,
            "source_packets": [],
            "resolved_citations": [],
            "claims": [],
            "potential_conflicts": [],
            "verification_status": "SUPPORTED",
            "grounding_score": 1.0,
            "citation_correctness": True,
        }
