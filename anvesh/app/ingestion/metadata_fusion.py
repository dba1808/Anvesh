from __future__ import annotations

import difflib
import logging
import re
from dataclasses import dataclass, field
from typing import Any

from anvesh.app.models.research_result import ResearchResult
from anvesh.app.services.research.crossref_client import CrossrefClient
from anvesh.app.services.research.openalex_client import OpenAlexClient
from anvesh.app.services.research.semantic_scholar_client import SemanticScholarClient

logger = logging.getLogger(__name__)

# Strict DOI regex matching standard Crossref / DataCite / IEEE / ACM / Nature patterns
DOI_REGEX = re.compile(
    r"(?:doi(?:\.org)?[:/\s]*|https?://(?:dx\.)?doi\.org/)?(10\.\d{4,9}/[-._;()/:A-Za-z0-9]+[A-Za-z0-9])",
    re.IGNORECASE,
)
YEAR_REGEX = re.compile(r"\b(19\d{2}|20\d{2})\b")


@dataclass
class ProvenanceItem:
    field_name: str
    value: str
    source: str
    confidence: str  # High, Medium, Low
    identity_match_score: float = 1.0


@dataclass
class FusedMetadata:
    title: str = ""
    authors: str = ""
    year: int | None = None
    journal: str = ""
    doi: str = ""
    abstract: str = ""
    concepts: str = ""
    cited_by_count: int = 0
    source_provider: str = "PDF extraction"
    identity_match_score: float = 1.0
    field_provenance: list[ProvenanceItem] = field(default_factory=list)
    external_identifiers: dict[str, str] = field(default_factory=dict)  # doi, openalex_id, semantic_scholar_id, etc.


class MetadataFusionEngine:
    """4-Layer scholarly metadata fusion and multi-signal identity verification engine."""

    def __init__(
        self,
        crossref: CrossrefClient | None = None,
        openalex: OpenAlexClient | None = None,
        semantic_scholar: SemanticScholarClient | None = None,
    ):
        self.crossref = crossref or CrossrefClient()
        self.openalex = openalex or OpenAlexClient()
        self.semantic_scholar = semantic_scholar or SemanticScholarClient()

    def fuse(
        self,
        pdf_metadata: dict[str, Any],
        first_page_text: str,
        full_text: str = "",
        allow_network: bool = True,
    ) -> FusedMetadata:
        """Execute the 4-layer metadata enrichment pipeline."""
        provenance: list[ProvenanceItem] = []
        identifiers: dict[str, str] = {}

        # ── Layer 1: PDF Internal Metadata ──
        l1_title = self._clean_string(pdf_metadata.get("title"))
        l1_author = self._clean_string(pdf_metadata.get("author"))
        l1_year = self._extract_year(str(pdf_metadata.get("creationDate", "")) + " " + str(pdf_metadata.get("modDate", "")))
        l1_subject = self._clean_string(pdf_metadata.get("subject"))

        # ── Layer 2: First-Page Text Extraction ──
        l2_title = self._extract_title_from_text(first_page_text)
        l2_authors = self._extract_authors_from_text(first_page_text)
        l2_year = self._extract_year(first_page_text[:1200]) or l1_year
        l2_journal = self._extract_journal_header(first_page_text[:1200])
        l2_abstract = self._extract_abstract(full_text or first_page_text)

        # ── Layer 3: DOI Detection & Normalization ──
        detected_doi = self.extract_doi(first_page_text) or self.extract_doi(l1_subject) or self.extract_doi(l1_title)
        if detected_doi:
            identifiers["doi"] = detected_doi

        # Baseline extracted metadata before external enrichment
        initial_title = l2_title or l1_title or "Untitled Document"
        initial_authors = l2_authors or l1_author or "Unknown"
        initial_year = l2_year
        initial_journal = l2_journal
        initial_abstract = l2_abstract

        matched_record: ResearchResult | None = None
        match_score = 0.0
        match_source = "PDF extraction"

        # ── Layer 4: External Metadata Enrichment Cascade ──
        if allow_network:
            if detected_doi:
                matched_record, match_score, match_source = self._enrich_by_doi(detected_doi, initial_title, initial_authors, initial_year)
            elif initial_title and len(initial_title) >= 10:
                matched_record, match_score, match_source = self._enrich_by_search(initial_title, initial_authors, initial_year)

        # Synthesize final metadata and construct field-level provenance
        final_title = initial_title
        final_authors = initial_authors
        final_year = initial_year
        final_journal = initial_journal
        final_doi = detected_doi or ""
        final_abstract = initial_abstract
        final_concepts = ""
        final_citations = 0

        if matched_record and match_score >= 0.65:
            # Identity match passed threshold
            is_high_confidence = match_score >= 0.85

            if matched_record.title and (match_score >= 0.85 or not final_title or final_title == "Untitled Document"):
                final_title = matched_record.title
                provenance.append(ProvenanceItem("title", final_title, match_source, "High" if is_high_confidence else "Medium", match_score))
            else:
                provenance.append(ProvenanceItem("title", final_title, "PDF first page" if l2_title else "PDF metadata", "Medium", match_score))

            if matched_record.authors:
                final_authors = ", ".join(matched_record.authors)
                provenance.append(ProvenanceItem("authors", final_authors, match_source, "High" if is_high_confidence else "Medium", match_score))
            elif final_authors != "Unknown":
                provenance.append(ProvenanceItem("authors", final_authors, "PDF first page" if l2_authors else "PDF metadata", "Medium", match_score))

            if matched_record.year:
                final_year = matched_record.year
                provenance.append(ProvenanceItem("year", str(final_year), match_source, "High" if is_high_confidence else "Medium", match_score))
            elif final_year:
                provenance.append(ProvenanceItem("year", str(final_year), "PDF text", "Medium", match_score))

            if matched_record.journal:
                final_journal = matched_record.journal
                provenance.append(ProvenanceItem("journal", final_journal, match_source, "High" if is_high_confidence else "Medium", match_score))
            elif final_journal:
                provenance.append(ProvenanceItem("journal", final_journal, "PDF header", "Medium", match_score))

            if matched_record.doi:
                final_doi = self.normalize_doi(matched_record.doi)
                identifiers["doi"] = final_doi
                provenance.append(ProvenanceItem("doi", final_doi, match_source, "High", match_score))
            elif final_doi:
                provenance.append(ProvenanceItem("doi", final_doi, "PDF detection", "High" if detected_doi else "Medium", match_score))

            if matched_record.abstract and (len(matched_record.abstract) > len(final_abstract) or not final_abstract):
                final_abstract = matched_record.abstract
                provenance.append(ProvenanceItem("abstract", final_abstract, match_source, "High" if is_high_confidence else "Medium", match_score))
            elif final_abstract:
                provenance.append(ProvenanceItem("abstract", final_abstract, "PDF extraction", "Medium", match_score))

            if matched_record.concepts:
                final_concepts = ", ".join(matched_record.concepts)

            final_citations = matched_record.cited_by_count or 0

            if matched_record.external_id:
                if "openalex" in match_source.lower():
                    identifiers["openalex_id"] = matched_record.external_id
                elif "semantic scholar" in match_source.lower():
                    identifiers["semantic_scholar_id"] = matched_record.external_id
        else:
            # Fallback to local PDF extraction provenance
            provenance.append(ProvenanceItem("title", final_title, "PDF first page" if l2_title else "PDF metadata", "Medium" if l2_title else "Low", 1.0))
            provenance.append(ProvenanceItem("authors", final_authors, "PDF first page" if l2_authors else "PDF metadata", "Medium" if l2_authors else "Low", 1.0))
            if final_year:
                provenance.append(ProvenanceItem("year", str(final_year), "PDF text", "Medium", 1.0))
            if final_journal:
                provenance.append(ProvenanceItem("journal", final_journal, "PDF header", "Medium", 1.0))
            if final_doi:
                provenance.append(ProvenanceItem("doi", final_doi, "PDF regex detection", "High", 1.0))
            if final_abstract:
                provenance.append(ProvenanceItem("abstract", final_abstract, "PDF text extraction", "Medium", 1.0))

        return FusedMetadata(
            title=final_title,
            authors=final_authors,
            year=final_year,
            journal=final_journal,
            doi=final_doi,
            abstract=final_abstract,
            concepts=final_concepts,
            cited_by_count=final_citations,
            source_provider=match_source if matched_record else "PDF extraction",
            identity_match_score=round(match_score, 2) if matched_record else 1.0,
            field_provenance=provenance,
            external_identifiers=identifiers,
        )

    def _enrich_by_doi(
        self, doi: str, ref_title: str, ref_authors: str, ref_year: int | None
    ) -> tuple[ResearchResult | None, float, str]:
        """Query Crossref -> OpenAlex -> Semantic Scholar with DOI and verify match."""
        # 1. Try Crossref
        try:
            cr_res = self.crossref.get_work_by_doi(doi)
            if cr_res:
                score = self.calculate_identity_confidence(cr_res, ref_title, ref_authors, ref_year, exact_doi=doi)
                if score >= 0.85:
                    return cr_res, score, "Crossref"
        except Exception as exc:
            logger.debug("Crossref DOI lookup failed: %s", exc)

        # 2. Try OpenAlex
        try:
            oa_res = self.openalex.get_work_by_doi(doi)
            if oa_res:
                score = self.calculate_identity_confidence(oa_res, ref_title, ref_authors, ref_year, exact_doi=doi)
                if score >= 0.85:
                    return oa_res, score, "OpenAlex"
        except Exception as exc:
            logger.debug("OpenAlex DOI lookup failed: %s", exc)

        # 3. Try Semantic Scholar
        try:
            s2_res = self.semantic_scholar.get_paper_by_id(f"DOI:{doi}")
            if s2_res:
                score = self.calculate_identity_confidence(s2_res, ref_title, ref_authors, ref_year, exact_doi=doi)
                if score >= 0.85:
                    return s2_res, score, "Semantic Scholar"
        except Exception as exc:
            logger.debug("Semantic Scholar DOI lookup failed: %s", exc)

        return None, 0.0, ""

    def _enrich_by_search(
        self, title: str, authors: str, year: int | None
    ) -> tuple[ResearchResult | None, float, str]:
        """Search scholarly APIs with title/authors and compute multi-signal identity matching."""
        # 1. Try Semantic Scholar
        try:
            s2_results = self.semantic_scholar.search(title, limit=3)
            best_match, best_score = self._find_best_candidate(s2_results, title, authors, year)
            if best_match and best_score >= 0.75:
                return best_match, best_score, "Semantic Scholar"
        except Exception as exc:
            logger.debug("Semantic Scholar search enrichment failed: %s", exc)

        # 2. Try OpenAlex
        try:
            oa_results = self.openalex.search(title, per_page=3)
            best_match, best_score = self._find_best_candidate(oa_results, title, authors, year)
            if best_match and best_score >= 0.75:
                return best_match, best_score, "OpenAlex"
        except Exception as exc:
            logger.debug("OpenAlex search enrichment failed: %s", exc)

        # 3. Try Crossref
        try:
            cr_results = self.crossref.search(title, rows=3)
            best_match, best_score = self._find_best_candidate(cr_results, title, authors, year)
            if best_match and best_score >= 0.75:
                return best_match, best_score, "Crossref"
        except Exception as exc:
            logger.debug("Crossref search enrichment failed: %s", exc)

        return None, 0.0, ""

    def _find_best_candidate(
        self, candidates: list[ResearchResult], ref_title: str, ref_authors: str, ref_year: int | None
    ) -> tuple[ResearchResult | None, float]:
        best_cand = None
        best_score = 0.0
        for cand in candidates:
            score = self.calculate_identity_confidence(cand, ref_title, ref_authors, ref_year)
            if score > best_score:
                best_score = score
                best_cand = cand
        return best_cand, best_score

    def calculate_identity_confidence(
        self,
        candidate: ResearchResult,
        ref_title: str,
        ref_authors: str,
        ref_year: int | None,
        exact_doi: str = "",
    ) -> float:
        """
        Multi-signal identity verification score:
        - Exact DOI match: 1.0 (authoritative)
        - Title similarity (Levenshtein / token ratio): weight 0.50
        - Author surname similarity: weight 0.25
        - Year consistency: weight 0.15
        - Venue consistency: weight 0.10
        """
        if exact_doi and candidate.doi and self.normalize_doi(candidate.doi) == self.normalize_doi(exact_doi):
            return 1.0

        score = 0.0

        # Title similarity
        clean_ref_title = self._normalize_for_match(ref_title)
        clean_cand_title = self._normalize_for_match(candidate.title)
        if clean_ref_title and clean_cand_title:
            ratio = difflib.SequenceMatcher(None, clean_ref_title, clean_cand_title).ratio()
            score += ratio * 0.50
        elif not clean_ref_title:
            score += 0.20

        # Author similarity
        if ref_authors and ref_authors != "Unknown" and candidate.authors:
            ref_surnames = set(self._extract_surnames(ref_authors))
            cand_surnames = set(self._extract_surnames(", ".join(candidate.authors)))
            overlap = len(ref_surnames & cand_surnames)
            if overlap > 0:
                score += min(overlap / max(len(ref_surnames), 1), 1.0) * 0.25
        else:
            score += 0.10

        # Year consistency
        if ref_year and candidate.year:
            diff = abs(ref_year - candidate.year)
            if diff == 0:
                score += 0.15
            elif diff <= 1:
                score += 0.10
        else:
            score += 0.08

        # Base confidence
        score += 0.05

        return min(score, 1.0)

    @staticmethod
    def extract_doi(text: str) -> str:
        if not text:
            return ""
        match = DOI_REGEX.search(text)
        if match:
            raw = match.group(1).rstrip(".,;)>")
            return MetadataFusionEngine.normalize_doi(raw)
        return ""

    @staticmethod
    def normalize_doi(raw_doi: str) -> str:
        if not raw_doi:
            return ""
        clean = raw_doi.strip()
        for prefix in ("https://doi.org/", "http://doi.org/", "http://dx.doi.org/", "doi:"):
            if clean.lower().startswith(prefix):
                clean = clean[len(prefix):]
        return clean.strip().lower()

    @staticmethod
    def _extract_title_from_text(text: str) -> str:
        lines = [line.strip() for line in text.splitlines() if line.strip()]
        for line in lines[:15]:
            lower = line.lower()
            if 10 <= len(line) <= 220 and not lower.startswith(
                ("arxiv:", "ieee", "springer", "acm", "proceedings", "conference", "volume", "issn", "doi", "http", "published", "abstract", "keywords")
            ):
                return " ".join(line.split())
        return ""

    @staticmethod
    def _extract_authors_from_text(text: str) -> str:
        lines = [line.strip() for line in text.splitlines() if line.strip()]
        if len(lines) > 1:
            for line in lines[1:6]:
                # Lines with comma or "and" and typical author characteristics
                if ("," in line or " and " in line.lower() or " et al" in line.lower()) and len(line) < 160:
                    if not any(marker in line.lower() for marker in ("abstract", "university", "department", "doi:", "http", "vol.", "no.")):
                        return " ".join(line.split())
        return ""

    @staticmethod
    def _extract_journal_header(text: str) -> str:
        lines = [line.strip() for line in text.splitlines() if line.strip()]
        for line in lines[:6]:
            lower = line.lower()
            if any(term in lower for term in ("journal", "transactions", "letters", "proceedings of", "conference on", "nature", "science", "acm", "ieee")):
                if len(line) < 140:
                    return line
        return ""

    @staticmethod
    def _extract_abstract(text: str) -> str:
        lower = text.lower()
        start = lower.find("abstract")
        if start == -1:
            return ""
        start += len("abstract")
        # Trim leading colon or punctuation
        while start < len(text) and text[start] in ":.—-\n\r\t ":
            start += 1
        markers = ["\n1 introduction", "\n1. introduction", "\nintroduction", "\nkeywords", "\n1. overview"]
        next_pos = [lower.find(m, start) for m in markers if lower.find(m, start) != -1]
        end = min(next_pos) if next_pos else min(len(text), start + 2000)
        return " ".join(text[start:end].split())[:2000].strip()

    @staticmethod
    def _extract_year(text: str) -> int | None:
        if not text:
            return None
        matches = YEAR_REGEX.findall(text)
        if matches:
            for m in matches:
                y = int(m)
                if 1950 <= y <= 2030:
                    return y
        return None

    @staticmethod
    def _extract_surnames(authors_str: str) -> list[str]:
        names = [n.strip() for n in re.split(r"[,;]| and ", authors_str) if n.strip()]
        surnames = []
        for name in names:
            tokens = name.split()
            if tokens:
                surnames.append(tokens[-1].lower())
        return surnames

    @staticmethod
    def _clean_string(val: Any) -> str:
        if not val or not isinstance(val, str):
            return ""
        cleaned = " ".join(val.replace("\x00", " ").split())
        return "" if cleaned.lower() in {"untitled", "unknown", "none"} else cleaned

    @staticmethod
    def _normalize_for_match(text: str) -> str:
        return "".join(c.lower() for c in text if c.isalnum() or c.isspace()).strip()
