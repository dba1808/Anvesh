from __future__ import annotations

from anvesh.app.models.research_result import ResearchResult
from anvesh.app.services.research.research_service import ResearchService


def test_smart_search_doi_detection(test_settings):
    service = ResearchService(test_settings)

    # DOI string
    doi_str = "10.48550/arXiv.1706.03762"
    assert service.extract_and_normalize_doi(doi_str) == "10.48550/arxiv.1706.03762"

    # DOI URL
    doi_url = "https://doi.org/10.1038/nature12373"
    assert service.extract_and_normalize_doi(doi_url) == "10.1038/nature12373"

    # Regular keyword query is not treated as DOI
    assert service.extract_and_normalize_doi("multimodal retrieval augmented generation") == ""


def test_deterministic_relevance_scoring():
    query = "transformer architectures for medical imaging"

    # Exact topic match with high citations & OA
    p1 = ResearchResult(
        title="Transformer Architectures for Medical Image Segmentation",
        authors=["Alice Doctor", "Bob Surgeon"],
        year=2023,
        cited_by_count=450,
        open_access_url="https://example.com/oa.pdf",
    )
    score1 = ResearchService._calculate_relevance_score(query, p1, provider_count=2)

    # Completely unrelated query
    p2 = ResearchResult(
        title="Medieval agricultural patterns in Northern Europe",
        authors=["Historian One"],
        year=2001,
        cited_by_count=5,
    )
    score2 = ResearchService._calculate_relevance_score(query, p2, provider_count=1)

    assert score1 > score2
    assert score1 >= 0.60
    assert score2 <= 0.20


def test_filter_matching():
    # Year range
    assert ResearchService._matches_year_range(2022, "2020-2024") is True
    assert ResearchService._matches_year_range(2018, "2020-2024") is False
    assert ResearchService._matches_year_range(2023, "2023") is True

    # Author
    authors = ["Ashish Vaswani", "Noam Shazeer", "Niki Parmar"]
    assert ResearchService._matches_author(authors, "Vaswani") is True
    assert ResearchService._matches_author(authors, "Noam") is True
    assert ResearchService._matches_author(authors, "LeCun") is False

    # Topic
    topics = ["Transformers", "Natural Language Processing", "Attention"]
    assert ResearchService._matches_topic(topics, "Attention") is True
    assert ResearchService._matches_topic(topics, "Quantum") is False
