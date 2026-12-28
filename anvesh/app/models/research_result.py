from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class ResearchResult:
    """Normalized research result and research-ready paper object from scholarly API sources."""

    title: str = ""
    subtitle: str = ""
    authors: list[str] = field(default_factory=list)
    author_affiliations: list[str] = field(default_factory=list)
    year: int | None = None
    publication_date: str = ""
    journal: str = ""  # Venue / Container / Journal / Conference
    publisher: str = ""
    volume: str = ""
    issue: str = ""
    pages: str = ""
    article_number: str = ""
    doi: str = ""
    isbn: str = ""
    issn: str = ""
    abstract: str = ""
    concepts: list[str] = field(default_factory=list)  # Topics / Fields of study / Keywords
    cited_by_count: int | None = None
    reference_count: int | None = None
    open_access_status: str = ""  # Open Access, Free Full Text, Publisher Access Required, Full Text Not Found
    open_access_url: str | None = None
    open_access_source_type: str = ""  # arXiv, Publisher Open Access, Institutional Repository, Unpaywall
    external_id: str = ""
    openalex_id: str = ""
    semantic_scholar_id: str = ""
    crossref_id: str = ""
    arxiv_id: str = ""
    pubmed_id: str = ""
    source: str = ""  # OpenAlex, Crossref, Semantic Scholar, or Multi-provider
    sources: list[str] = field(default_factory=list)
    source_url: str = ""
    tldr: str = ""
    relevance_score: float = 0.0
    field_provenance: dict[str, dict[str, Any]] = field(default_factory=dict)
    # ── New fields added in deep-discovery upgrade ──
    scopus_id: str = ""
    scopus_indexed: str = ""  # "Verified" | "Not verified" | ""
    doc_type: str = ""  # "journal-article" | "conference-paper" | "review" | "preprint" | "book-chapter" | "other"
    oa_label: str = ""  # canonical: Open Access | Green OA | Repository Copy | Accepted Manuscript | Preprint | Free Full Text | Paywalled | Access Status Unknown
    oa_repository_url: str | None = None  # repository / green OA copy URL (distinct from publisher OA URL)

    @property
    def canonical_doi(self) -> str:
        """Returns clean normalized lowercase DOI without URL prefix."""
        if not self.doi:
            return ""
        clean = self.doi.strip().lower()
        for prefix in ("https://doi.org/", "http://doi.org/", "http://dx.doi.org/", "doi:"):
            if clean.startswith(prefix):
                clean = clean[len(prefix):]
        return clean.strip()

    @property
    def doi_url(self) -> str:
        if not self.doi:
            return ""
        clean = self.doi.strip()
        for prefix in ("https://doi.org/", "http://doi.org/", "http://dx.doi.org/", "doi:"):
            if clean.lower().startswith(prefix):
                clean = clean[len(prefix):]
                break
        return f"https://doi.org/{clean.strip()}"

    @property
    def display_authors(self) -> str:
        if not self.authors:
            return "Unknown"
        if len(self.authors) <= 3:
            return ", ".join(self.authors)
        return f"{self.authors[0]} et al."

    @property
    def authors_str(self) -> str:
        return self.display_authors

    @property
    def resolved_open_access_status(self) -> str:
        if self.open_access_status:
            return self.open_access_status
        if self.open_access_url:
            return "Open Access"
        return "Publisher Access Required"

    def _derive_oa_label(self) -> str:
        """Derive a canonical OA label from available status/URL fields."""
        if self.oa_label:
            return self.oa_label
        status = (self.open_access_status or "").lower()
        url = self.open_access_url or self.oa_repository_url or ""
        src = (self.open_access_source_type or "").lower()
        if not url and "paywalled" not in status and "publisher access" not in status and not status:
            return "Access Status Unknown"
        if "arxiv" in src or "preprint" in src or "arxiv" in url.lower():
            return "Preprint"
        if "repository" in src or "institutional" in src or "green" in status:
            return "Repository Copy"
        if "accepted" in src or "accepted" in status:
            return "Accepted Manuscript"
        if "gold" in status or "gold" in src:
            return "Open Access"
        if "open access" in status or "free" in status:
            return "Open Access"
        if url:
            return "Free Full Text"
        if "publisher" in status or "paywalled" in status:
            return "Paywalled"
        return "Access Status Unknown"

    def to_dict(self) -> dict[str, Any]:
        return {
            "title": self.title,
            "subtitle": self.subtitle,
            "authors": list(self.authors),
            "authors_str": self.authors_str,
            "display_authors": self.display_authors,
            "author_affiliations": list(self.author_affiliations),
            "year": self.year,
            "publication_date": self.publication_date,
            "journal": self.journal,
            "publisher": self.publisher,
            "volume": self.volume,
            "issue": self.issue,
            "pages": self.pages,
            "article_number": self.article_number,
            "doi": self.canonical_doi or self.doi,
            "canonical_doi": self.canonical_doi,
            "doi_url": self.doi_url,
            "isbn": self.isbn,
            "issn": self.issn,
            "abstract": self.abstract,
            "concepts": list(self.concepts),
            "cited_by_count": self.cited_by_count,
            "reference_count": self.reference_count,
            "open_access_status": self.resolved_open_access_status,
            "open_access_url": self.open_access_url,
            "open_access_source_type": self.open_access_source_type,
            "external_id": self.external_id,
            "openalex_id": self.openalex_id,
            "semantic_scholar_id": self.semantic_scholar_id,
            "crossref_id": self.crossref_id,
            "arxiv_id": self.arxiv_id,
            "pubmed_id": self.pubmed_id,
            "source": self.source,
            "sources": list(self.sources) if self.sources else ([self.source] if self.source else []),
            "source_url": self.source_url,
            "tldr": self.tldr,
            "relevance_score": self.relevance_score,
            "field_provenance": dict(self.field_provenance),
            # deep-discovery upgrade fields
            "scopus_id": self.scopus_id,
            "scopus_indexed": self.scopus_indexed,
            "doc_type": self.doc_type,
            "oa_label": self.oa_label or self._derive_oa_label(),
            "oa_repository_url": self.oa_repository_url,
        }
