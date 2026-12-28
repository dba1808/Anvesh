from __future__ import annotations

import logging
import re
import uuid
from typing import Any, Dict, List, Optional, Tuple

from anvesh.app.services.rag.context_builder import SourcePacket

logger = logging.getLogger(__name__)


class AnswerVerifier:
    """Performs concept-level claim verification, numerical validation, and potential conflict detection."""

    def extract_claims(self, answer_text: str) -> List[Dict[str, Any]]:
        """Splits answer into atomic claim statements with their cited source numbers."""
        sentences = re.split(r"(?<=[.!?])\s+", answer_text.strip())
        claims = []

        for sent in sentences:
            sent_clean = sent.strip()
            if not sent_clean or len(sent_clean) < 15:
                continue
            # Skip pure markdown headers or bullet headers
            if sent_clean.startswith("#") or (sent_clean.endswith(":") and len(sent_clean) < 45):
                continue

            # Find cited source numbers in this sentence
            citations = []
            matches = re.findall(r"\[(\d+(?:\s*,\s*\d+)*)\]", sent_clean)
            for m in matches:
                for n in m.split(","):
                    if n.strip().isdigit():
                        citations.append(int(n.strip()))

            # Strip bracketed citations BEFORE extracting numerical claims to prevent citation indices [1], [2]
            # from being falsely treated as quantitative assertions
            sent_without_cits = re.sub(r"\[\d+(?:\s*,\s*\d+)*\]", "", sent_clean)

            # Extract genuine quantitative values (percentages, decimals, metrics, large numbers)
            raw_nums = re.findall(r"\b\d+(?:\.\d+)?%?\b", sent_without_cits)
            meaningful_nums = [
                n for n in raw_nums
                if "%" in n or "." in n or (n.isdigit() and len(n) >= 2)
            ]

            claims.append({
                "claim_id": str(uuid.uuid4()),
                "claim_text": sent_clean,
                "source_numbers": sorted(list(set(citations))),
                "extracted_numbers": meaningful_nums,
            })

        return claims

    def verify_claim(
        self, claim: Dict[str, Any], source_packets: List[SourcePacket]
    ) -> Tuple[str, str, Dict[str, Any]]:
        """
        Concept-level verification of an individual claim against its cited sources.
        Returns (verification_status, support_level, numerical_details).
        Statuses: SUPPORTED, PARTIALLY_SUPPORTED, UNSUPPORTED, CONFLICTING, UNVERIFIED.
        """
        claim_text = claim["claim_text"]
        # Filter out common stop words to focus on content concepts
        stop_words = {
            "this", "that", "these", "those", "with", "from", "have", "been",
            "were", "which", "their", "there", "about", "would", "could",
            "should", "paper", "author", "authors", "study", "presents",
            "proposes", "using", "based", "shows", "results", "model"
        }
        all_words = re.findall(r"\w{3,}", claim_text.lower())
        claim_words = {w for w in all_words if w not in stop_words}
        if not claim_words:
            claim_words = set(all_words)

        cited_nums = claim.get("source_numbers", [])
        if not cited_nums:
            # If sentence has no bracket citation, check if its concepts overlap with sources
            all_source_words = set()
            for p in source_packets:
                all_source_words.update(re.findall(r"\w{3,}", p.text.lower()))
            overlap = len(claim_words.intersection(all_source_words)) / max(1, len(claim_words))
            if overlap >= 0.20:
                return "SUPPORTED", "MEDIUM", {}
            elif overlap >= 0.10:
                return "PARTIALLY_SUPPORTED", "LOW", {}
            return "PARTIALLY_SUPPORTED", "LOW", {}

        source_map = {p.source_number: p for p in source_packets}
        relevant_packets = [source_map[n] for n in cited_nums if n in source_map]

        if not relevant_packets:
            return "UNSUPPORTED", "LOW", {}

        extracted_nums = claim.get("extracted_numbers", [])

        # Check entity-value-context alignment for numbers
        num_verified = True
        num_found = bool(extracted_nums)
        num_info: Dict[str, Any] = {}

        if extracted_nums:
            for num in extracted_nums:
                num_core = num.rstrip("%")
                num_in_source = any(num in p.text or num_core in p.text for p in relevant_packets)
                if not num_in_source:
                    num_verified = False
                else:
                    num_info["matched_value"] = num

        # Keyword / token overlap check
        combined_source_words = set()
        for p in relevant_packets:
            combined_source_words.update(re.findall(r"\w{3,}", p.text.lower()))

        overlap = len(claim_words.intersection(combined_source_words)) / max(1, len(claim_words))

        if num_found and not num_verified:
            num_info["note"] = "Numerical assertion does not match cited source evidence"
            return "UNSUPPORTED", "LOW", num_info

        if overlap >= 0.20 and (not num_found or num_verified):
            return "SUPPORTED", "HIGH", num_info
        elif overlap >= 0.10:
            return "PARTIALLY_SUPPORTED", "MEDIUM", num_info
        elif overlap > 0.04:
            return "PARTIALLY_SUPPORTED", "LOW", num_info
        else:
            return "UNSUPPORTED", "LOW", num_info

    def detect_potential_conflicts(
        self, source_packets: List[SourcePacket]
    ) -> List[Dict[str, Any]]:
        """
        Requirement 6: Potential Conflict Detection.
        Identifies potentially conflicting findings across multi-paper sources.
        Never automatically decides which paper is correct.
        """
        conflicts = []
        if len(source_packets) < 2:
            return conflicts

        # Compare pairs of source packets from distinct documents
        for i in range(len(source_packets)):
            for j in range(i + 1, len(source_packets)):
                p1 = source_packets[i]
                p2 = source_packets[j]
                if p1.document_id == p2.document_id:
                    continue

                # Conflict heuristics: look for opposing evaluative words or contradictory metric assertions
                p1_lower = p1.text.lower()
                p2_lower = p2.text.lower()

                conflict_found = False
                reason = ""

                # Example pattern: "outperforms" vs "outperforms" with switched entities
                if ("outperforms" in p1_lower or "superior" in p1_lower) and (
                    "outperforms" in p2_lower or "superior" in p2_lower
                ):
                    # Check if they mention overlapping model terms
                    p1_words = set(re.findall(r"\b[A-Z][a-zA-Z0-9_\-]+\b", p1.text))
                    p2_words = set(re.findall(r"\b[A-Z][a-zA-Z0-9_\-]+\b", p2.text))
                    overlap_entities = p1_words.intersection(p2_words)
                    if overlap_entities:
                        conflict_found = True
                        reason = f"Opposing performance claims regarding {', '.join(list(overlap_entities)[:2])}."

                if conflict_found:
                    conflicts.append({
                        "source_1": p1.source_number,
                        "source_2": p2.source_number,
                        "doc_1": p1.document_title,
                        "doc_2": p2.document_title,
                        "description": f"Potentially conflicting findings detected between [{p1.source_number}] and [{p2.source_number}]: {reason}",
                    })

        return conflicts

    def verify_answer(
        self, answer_text: str, source_packets: List[SourcePacket]
    ) -> Dict[str, Any]:
        """Runs full verification suite on generated answer."""
        claims = self.extract_claims(answer_text)
        verified_claims = []
        supported_count = 0

        for c in claims:
            status, support_lvl, num_details = self.verify_claim(c, source_packets)
            c["verification_status"] = status
            c["support_level"] = support_lvl
            c["numerical_data"] = num_details
            verified_claims.append(c)
            if status in ("SUPPORTED", "PARTIALLY_SUPPORTED"):
                supported_count += 1

        grounding_score = (
            supported_count / max(1, len(verified_claims)) if verified_claims else 1.0
        )

        overall_status = "SUPPORTED"
        if grounding_score < 0.25:
            overall_status = "UNSUPPORTED"
        elif grounding_score < 0.60:
            overall_status = "PARTIALLY_SUPPORTED"

        conflicts = self.detect_potential_conflicts(source_packets)

        return {
            "overall_status": overall_status,
            "grounding_score": round(grounding_score, 2),
            "claims": verified_claims,
            "potential_conflicts": conflicts,
        }
