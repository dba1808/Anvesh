from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)


@dataclass
class SourcePacket:
    source_number: int  # 1, 2, 3...
    chunk_id: Optional[str]
    document_id: str
    document_title: str
    page_number: int
    section_path: str
    evidence_type: str
    evidence_id: Optional[str]
    text: str
    bbox: List[float] = field(default_factory=list)

    def to_prompt_text(self) -> str:
        lines = [
            f"SOURCE [{self.source_number}]",
            f"Document: {self.document_title}",
            f"Page: {self.page_number}",
            f"Section: {self.section_path}",
            f"Evidence Type: {self.evidence_type}",
        ]
        if self.evidence_id:
            lines.append(f"Evidence ID: {self.evidence_id}")
        lines.append(f"Text:\n{self.text.strip()}\n")
        return "\n".join(lines)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "source_number": self.source_number,
            "chunk_id": self.chunk_id,
            "document_id": self.document_id,
            "document_title": self.document_title,
            "page_number": self.page_number,
            "section_path": self.section_path,
            "evidence_type": self.evidence_type,
            "evidence_id": self.evidence_id,
            "text": self.text,
            "bbox": self.bbox,
        }


class ContextBuilder:
    """Assembles retrieved chunks into numbered source packets respecting token budgets."""

    def __init__(self, max_tokens: int = 3500) -> None:
        self.max_tokens = max_tokens

    def estimate_tokens(self, text: str) -> int:
        return max(1, len(text.split()))

    def build_context(
        self,
        retrieved_chunks: List[Dict[str, Any]],
        selected_evidence: Optional[List[Dict[str, Any]]] = None,
    ) -> tuple[str, List[SourcePacket]]:
        """
        Builds a numbered context string and corresponding SourcePacket list.
        If selected_evidence is provided (from the 'Ask using selected evidence' workflow),
        it is prioritized at the very top of the packet list.
        """
        packets: List[SourcePacket] = []
        source_idx = 1
        current_tokens = 0

        # 1. Include pre-selected evidence first
        if selected_evidence:
            for ev in selected_evidence:
                sp = SourcePacket(
                    source_number=source_idx,
                    chunk_id=ev.get("chunk_id"),
                    document_id=ev.get("document_id", ""),
                    document_title=ev.get("document_title", "Selected Paper"),
                    page_number=ev.get("page_number", 1),
                    section_path=ev.get("section_path", "Evidence"),
                    evidence_type=ev.get("source_type", "selected_evidence"),
                    evidence_id=ev.get("evidence_id"),
                    text=ev.get("text", ""),
                    bbox=ev.get("bbox", []),
                )
                tokens = self.estimate_tokens(sp.text)
                if current_tokens + tokens <= self.max_tokens:
                    packets.append(sp)
                    current_tokens += tokens
                    source_idx += 1

        # 2. Add retrieved chunks
        seen_chunk_ids = {p.chunk_id for p in packets if p.chunk_id}
        for chunk in retrieved_chunks:
            cid = chunk.get("chunk_id")
            if cid and cid in seen_chunk_ids:
                continue

            sp = SourcePacket(
                source_number=source_idx,
                chunk_id=cid,
                document_id=chunk.get("document_id", ""),
                document_title=chunk.get("document_title", "Paper"),
                page_number=chunk.get("page_number", 1),
                section_path=chunk.get("section_path", "Main"),
                evidence_type=chunk.get("source_type", "paragraph"),
                evidence_id=chunk.get("evidence_id"),
                text=chunk.get("text", ""),
                bbox=chunk.get("bbox", []),
            )
            tokens = self.estimate_tokens(sp.text)
            if current_tokens + tokens <= self.max_tokens:
                packets.append(sp)
                current_tokens += tokens
                source_idx += 1
                if cid:
                    seen_chunk_ids.add(cid)
            else:
                # Token limit reached
                break

        formatted_context = "\n---\n".join([p.to_prompt_text() for p in packets])
        return formatted_context, packets
