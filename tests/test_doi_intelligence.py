from __future__ import annotations

from anvesh.app.services.research.research_service import ResearchService
from anvesh.app.ingestion.metadata_fusion import MetadataFusionEngine


def test_doi_extraction_and_normalization():
    # Various raw formats
    samples = [
        ("10.48550/arXiv.1706.03762", "10.48550/arxiv.1706.03762"),
        ("https://doi.org/10.1038/nature12373", "10.1038/nature12373"),
        ("http://dx.doi.org/10.1145/3308558.3313704", "10.1145/3308558.3313704"),
        ("doi:10.1016/j.artint.2020.103348", "10.1016/j.artint.2020.103348"),
        ("See full paper at https://doi.org/10.1109/TPAMI.2022.3168888 for details", "10.1109/tpami.2022.3168888"),
    ]

    for raw, expected in samples:
        norm_rs = ResearchService.extract_and_normalize_doi(raw)
        assert norm_rs == expected

        extracted_mf = MetadataFusionEngine.extract_doi(raw)
        assert extracted_mf == expected


def test_doi_single_paper_fusion(test_settings):
    service = ResearchService(test_settings)

    from anvesh.app.models.research_result import ResearchResult

    cr_record = ResearchResult(
        title="Attention Is All You Need",
        authors=["Ashish Vaswani", "Noam Shazeer"],
        year=2017,
        journal="Advances in Neural Information Processing Systems",
        publisher="Curran Associates, Inc.",
        volume="30",
        pages="5998-6008",
        doi="10.48550/arXiv.1706.03762",
        source="Crossref",
    )

    oa_record = ResearchResult(
        title="Attention Is All You Need",
        authors=["Ashish Vaswani", "Noam Shazeer", "Niki Parmar", "Jakob Uszkoreit"],
        author_affiliations=["Google Brain", "Google Research"],
        year=2017,
        abstract="The dominant sequence transduction models are based on complex recurrent or convolutional neural networks...",
        doi="10.48550/arxiv.1706.03762",
        cited_by_count=120000,
        open_access_url="https://arxiv.org/pdf/1706.03762.pdf",
        open_access_status="Open Access",
        openalex_id="https://openalex.org/W2964344444",
        source="OpenAlex",
    )

    fused = service._fuse_single_paper_records("10.48550/arxiv.1706.03762", [cr_record, oa_record])

    assert fused.title == "Attention Is All You Need"
    assert len(fused.authors) == 4
    assert len(fused.author_affiliations) == 2
    assert fused.publisher == "Curran Associates, Inc."
    assert fused.volume == "30"
    assert fused.cited_by_count == 120000
    assert fused.open_access_url == "https://arxiv.org/pdf/1706.03762.pdf"
    assert "Crossref" in fused.sources
    assert "OpenAlex" in fused.sources
    assert "doi" in fused.field_provenance
