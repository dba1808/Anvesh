import pytest
from anvesh.app.services.research.semantic_scholar_client import SemanticScholarClient


def test_semantic_scholar_parse_paper():
    client = SemanticScholarClient()
    mock_payload = {
        "paperId": "s2_12345",
        "title": "Graph Retrieval-Augmented Generation: A Survey",
        "authors": [{"name": "Author One"}, {"name": "Author Two"}],
        "year": 2024,
        "abstract": "A survey of GraphRAG techniques.",
        "venue": "ACL 2024",
        "citationCount": 42,
        "referenceCount": 35,
        "fieldsOfStudy": ["Computer Science", "Artificial Intelligence"],
        "externalIds": {"DOI": "10.1234/graphrag.2024"},
        "openAccessPdf": {"url": "https://example.com/paper.pdf"},
        "tldr": {"text": "This paper surveys graph-based RAG architectures."},
    }

    result = client._parse_paper(mock_payload)
    assert result.title == "Graph Retrieval-Augmented Generation: A Survey"
    assert result.authors == ["Author One", "Author Two"]
    assert result.year == 2024
    assert result.doi == "10.1234/graphrag.2024"
    assert result.cited_by_count == 42
    assert result.reference_count == 35
    assert result.open_access_url == "https://example.com/paper.pdf"
    assert result.tldr == "This paper surveys graph-based RAG architectures."
    assert result.source == "Semantic Scholar"
