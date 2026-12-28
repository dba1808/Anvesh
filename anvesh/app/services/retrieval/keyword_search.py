from __future__ import annotations

import logging
import re
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from anvesh.app.models.retrieval_models import DocumentChunk, ResearchCorpusDocument

logger = logging.getLogger(__name__)

_FTS_RESERVED = {"and", "or", "not", "near"}


class KeywordSearchService:
    """SQLite FTS5 keyword retrieval service with phrase matching, BM25 ranking, and strict scope filtering."""

    def __init__(self, session: Session) -> None:
        self.session = session

    def index_chunk(
        self,
        chunk_id: str,
        document_id: str,
        section_path: str,
        source_type: str,
        text_content: str,
    ) -> None:
        """Insert or update a chunk in the FTS5 virtual table."""
        clean_text = (text_content or "").replace("\x00", "")
        self.session.execute(
            text("DELETE FROM chunk_fts WHERE chunk_id = :chunk_id"),
            {"chunk_id": chunk_id},
        )
        self.session.execute(
            text(
                """
                INSERT INTO chunk_fts(chunk_id, document_id, section_path, source_type, text)
                VALUES(:chunk_id, :document_id, :section_path, :source_type, :text)
                """
            ),
            {
                "chunk_id": chunk_id,
                "document_id": document_id,
                "section_path": section_path or "",
                "source_type": source_type or "paragraph",
                "text": clean_text,
            },
        )

    def remove_document_chunks(self, document_id: str) -> None:
        """Delete all chunks for a document from FTS5."""
        self.session.execute(
            text("DELETE FROM chunk_fts WHERE document_id = :document_id"),
            {"document_id": document_id},
        )

    def clear_all(self) -> None:
        """Remove all rows from the FTS5 virtual table."""
        self.session.execute(text("DELETE FROM chunk_fts"))

    def count(self) -> int:
        try:
            row = self.session.execute(text("SELECT count(*) FROM chunk_fts")).fetchone()
            return int(row[0]) if row else 0
        except Exception:
            return 0

    def reindex_from_db(self) -> int:
        """Rebuild the FTS5 index entirely from DocumentChunk rows in SQLite."""
        self.clear_all()
        chunks = self.session.scalars(select(DocumentChunk).order_by(DocumentChunk.document_id, DocumentChunk.chunk_index)).all()
        for c in chunks:
            self.index_chunk(
                chunk_id=c.id,
                document_id=c.document_id,
                section_path=c.section_path,
                source_type=c.source_type,
                text_content=c.text,
            )
        return len(chunks)

    def _sanitize_fts_query(self, query: str) -> str:
        """
        Convert arbitrary user input into safe SQLite FTS5 query syntax.
        - Preserves quoted exact phrases
        - Preserves technical identifiers with hyphens/dots/slashes (e.g., ResNet-50, ViT-B/16)
        - Escapes FTS5 reserved operators
        - Never exposes malformed syntax errors
        """
        raw = (query or "").strip()
        if not raw:
            return ""

        quoted_phrases = re.findall(r'"([^"]+)"', raw)
        unquoted = re.sub(r'"[^"]+"', " ", raw)

        terms: List[str] = []
        for phrase in quoted_phrases:
            cleaned_phrase = re.sub(r'[^\w\s\-\./%]', " ", phrase).strip()
            cleaned_phrase = re.sub(r"\s+", " ", cleaned_phrase)
            if cleaned_phrase:
                # Escape embedded quotes just in case
                safe_phrase = cleaned_phrase.replace('"', "")
                terms.append(f'"{safe_phrase}"')

        tokens = re.findall(r"[A-Za-z0-9][A-Za-z0-9_\-\./]*", unquoted)
        for tok in tokens:
            t_clean = tok.strip(".-_/")
            if not t_clean:
                continue
            if len(t_clean) == 1 and not t_clean.isdigit():
                continue
            if t_clean.lower() in _FTS_RESERVED:
                continue
            if any(ch in t_clean for ch in ("-", ".", "/", "_")):
                terms.append(f'"{t_clean}"')
            elif len(t_clean) >= 3:
                terms.append(f"{t_clean}*")
            else:
                terms.append(f'"{t_clean}"')

        if not terms:
            return ""
        # Deduplicate preserving order
        seen = set()
        deduped = []
        for t in terms:
            key = t.lower()
            if key not in seen:
                seen.add(key)
                deduped.append(t)
        return " OR ".join(deduped[:24])

    def _resolve_allowed_docs(
        self,
        scope_type: str,
        document_ids: Optional[List[str]],
        corpus_id: Optional[str],
    ) -> Tuple[bool, Optional[List[str]]]:
        """Returns (is_valid_scope, allowed_document_ids_or_None_for_all)."""
        if scope_type in ("current_paper", "selected_papers"):
            if not document_ids:
                return False, []
            return True, list(document_ids)
        if scope_type == "corpus":
            if not corpus_id:
                return False, []
            doc_ids = list(
                self.session.scalars(
                    select(ResearchCorpusDocument.document_id).where(
                        ResearchCorpusDocument.corpus_id == corpus_id
                    )
                ).all()
            )
            if not doc_ids:
                return False, []
            return True, doc_ids
        return True, None

    def search(
        self,
        query_str: str,
        scope_type: str = "all",
        document_ids: Optional[List[str]] = None,
        corpus_id: Optional[str] = None,
        source_types: Optional[List[str]] = None,
        limit: int = 50,
    ) -> List[Tuple[str, float]]:
        """
        Execute a parameterized FTS5 BM25 search and return (chunk_id, positive_bm25_score).
        Higher scores represent stronger keyword matches.
        """
        valid_scope, allowed_docs = self._resolve_allowed_docs(scope_type, document_ids, corpus_id)
        if not valid_scope:
            return []

        fts_query = self._sanitize_fts_query(query_str)
        if not fts_query:
            return []

        sql_clauses = ["chunk_fts MATCH :query"]
        params: Dict[str, Any] = {"query": fts_query, "limit": max(1, int(limit))}

        if allowed_docs is not None:
            doc_placeholders = [f":doc_{i}" for i in range(len(allowed_docs))]
            sql_clauses.append(f"document_id IN ({', '.join(doc_placeholders)})")
            for i, d_id in enumerate(allowed_docs):
                params[f"doc_{i}"] = d_id

        if source_types:
            type_placeholders = [f":st_{i}" for i in range(len(source_types))]
            sql_clauses.append(f"source_type IN ({', '.join(type_placeholders)})")
            for i, st in enumerate(source_types):
                params[f"st_{i}"] = st

        where_clause = " AND ".join(sql_clauses)
        sql = f"""
            SELECT chunk_id, bm25(chunk_fts) as rank
            FROM chunk_fts
            WHERE {where_clause}
            ORDER BY rank ASC
            LIMIT :limit
        """

        try:
            results = self.session.execute(text(sql), params).fetchall()
            scored: List[Tuple[str, float]] = []
            for row in results:
                chunk_id = row[0]
                raw_bm25 = float(row[1])
                norm_score = max(0.01, -raw_bm25)
                scored.append((chunk_id, norm_score))
            return scored
        except Exception as exc:
            logger.warning("FTS5 query failed for '%s' (sanitized='%s'): %s", query_str, fts_query, exc)
            return []
