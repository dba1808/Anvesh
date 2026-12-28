from __future__ import annotations

import re
from typing import Any, Dict, List, Optional

from anvesh.app.services.rag.context_builder import SourcePacket


class CitationManager:
    """Extracts, validates, and resolves inline citation markers [1], [2] to source packets and Reader targets."""

    def extract_citations(self, text: str) -> List[int]:
        """Finds all bracketed citations e.g. [1], [2], [1, 2], [1-3] in answer text."""
        citations = set()
        matches = re.findall(r"\[(\d+(?:\s*,\s*\d+)*)\]", text)
        for m in matches:
            for num_str in m.split(","):
                num_clean = num_str.strip()
                if num_clean.isdigit():
                    citations.add(int(num_clean))
        return sorted(list(citations))

    def resolve_citations(
        self, text: str, source_packets: List[SourcePacket]
    ) -> List[Dict[str, Any]]:
        """Maps citations present in text to their resolved metadata for UI navigation."""
        source_map = {p.source_number: p for p in source_packets}
        cited_numbers = self.extract_citations(text)

        resolved = []
        for num in cited_numbers:
            packet = source_map.get(num)
            if packet:
                resolved.append({
                    "citation_number": num,
                    "document_id": packet.document_id,
                    "document_title": packet.document_title,
                    "page_number": packet.page_number,
                    "section_path": packet.section_path,
                    "evidence_type": packet.evidence_type,
                    "evidence_id": packet.evidence_id,
                    "bbox": packet.bbox,
                    "snippet": packet.text[:180] + "..." if len(packet.text) > 180 else packet.text,
                })
        return resolved

    def validate_citations(
        self, text: str, source_packets: List[SourcePacket]
    ) -> tuple[bool, List[int]]:
        """
        Validates whether all cited numbers actually exist in the supplied source packets.
        Returns (is_valid, list_of_hallucinated_citation_numbers).
        """
        valid_numbers = {p.source_number for p in source_packets}
        cited_numbers = self.extract_citations(text)
        hallucinated = [n for n in cited_numbers if n not in valid_numbers]
        return len(hallucinated) == 0, hallucinated
