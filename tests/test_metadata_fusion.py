import pytest
from anvesh.app.ingestion.metadata_fusion import MetadataFusionEngine
from anvesh.app.models.research_result import ResearchResult


def test_doi_extraction_and_normalization():
    # Various standard DOI representations
    text1 = "Published in Nature. doi: 10.1038/s41586-020-2649-2. Received 12 Jan."
    assert MetadataFusionEngine.extract_doi(text1) == "10.1038/s41586-020-2649-2"

    text2 = "Available at https://doi.org/10.1145/3318464.3389700"
    assert MetadataFusionEngine.extract_doi(text2) == "10.1145/3318464.3389700"

    text3 = "http://dx.doi.org/10.48550/arXiv.1706.03762"
    assert MetadataFusionEngine.extract_doi(text3) == "10.48550/arxiv.1706.03762"

    text4 = "No DOI here in this text."
    assert MetadataFusionEngine.extract_doi(text4) == ""


def test_multi_signal_identity_confidence_exact_doi():
    engine = MetadataFusionEngine()
    cand = ResearchResult(
        title="Attention Is All You Need",
        authors=["Ashish Vaswani", "Noam Shazeer"],
        year=2017,
        doi="10.48550/arxiv.1706.03762",
    )
    # Exact DOI match gives 1.0 confidence
    score = engine.calculate_identity_confidence(
        cand,
        ref_title="Attention Is All You Need",
        ref_authors="Vaswani et al.",
        ref_year=2017,
        exact_doi="10.48550/arXiv.1706.03762",
    )
    assert score == 1.0


def test_multi_signal_identity_confidence_fuzzy():
    engine = MetadataFusionEngine()
    cand = ResearchResult(
        title="Retrieval-Augmented Generation for Knowledge-Intensive NLP Tasks",
        authors=["Patrick Lewis", "Ethan Perez", "Aleksandra Piktus"],
        year=2020,
        doi="10.48550/arxiv.2005.11401",
    )
    # Similar title, overlapping author surname, same year -> high score
    score = engine.calculate_identity_confidence(
        cand,
        ref_title="Retrieval Augmented Generation for Knowledge-Intensive NLP",
        ref_authors="Lewis, Perez, et al.",
        ref_year=2020,
    )
    assert score >= 0.75

    # Completely unrelated paper -> low score
    bad_cand = ResearchResult(
        title="Quantum Computing in Superconducting Circuits",
        authors=["John Clarke", "Frank Wilhelm"],
        year=2008,
    )
    bad_score = engine.calculate_identity_confidence(
        bad_cand,
        ref_title="Retrieval Augmented Generation for Knowledge-Intensive NLP",
        ref_authors="Lewis, Perez, et al.",
        ref_year=2020,
    )
    assert bad_score < 0.40


def test_fusion_engine_offline_provenance():
    engine = MetadataFusionEngine()
    pdf_meta = {
        "title": "Deep Residual Learning for Image Recognition",
        "author": "Kaiming He, Xiangyu Zhang",
        "creationDate": "D:20151210",
    }
    first_page_text = (
        "Deep Residual Learning for Image Recognition\n"
        "Kaiming He, Xiangyu Zhang, Shaoqing Ren, Jian Sun\n"
        "doi: 10.1109/CVPR.2016.90\n"
        "Abstract\nDeeper neural networks are more difficult to train.\n"
        "1. Introduction\n"
    )

    fused = engine.fuse(pdf_meta, first_page_text, allow_network=False)
    assert fused.doi == "10.1109/cvpr.2016.90"
    assert "Residual" in fused.title
    assert len(fused.field_provenance) >= 4

    prov_fields = {p.field_name: p for p in fused.field_provenance}
    assert "doi" in prov_fields
    assert prov_fields["doi"].confidence == "High"
