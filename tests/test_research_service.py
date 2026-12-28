from __future__ import annotations

from anvesh.app.models.research_result import ResearchResult
from anvesh.app.services.research.cache import ResearchCache
from anvesh.app.services.research.research_service import ResearchService


def test_research_result_properties():
    res = ResearchResult(
        title="Attention Is All You Need",
        authors=["Ashish Vaswani", "Noam Shazeer", "Niki Parmar", "Jakob Uszkoreit"],
        year=2017,
        doi="10.48550/arXiv.1706.03762",
        source="OpenAlex",
    )
    assert res.authors_str == "Ashish Vaswani et al."
    assert res.doi_url == "https://doi.org/10.48550/arXiv.1706.03762"
    assert res.to_dict()["year"] == 2017


def test_research_cache(test_settings):
    cache = ResearchCache()
    sample_data = [{"title": "Cached Paper", "authors": ["Author"], "year": 2024}]

    cache.put("transformers", "OpenAlex", sample_data)
    retrieved = cache.get("transformers", "OpenAlex")

    assert retrieved is not None
    assert len(retrieved) == 1
    assert retrieved[0]["title"] == "Cached Paper"

    # Non-existent query returns None
    assert cache.get("nonexistent_query", "OpenAlex") is None
