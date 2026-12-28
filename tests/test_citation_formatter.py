from __future__ import annotations

from anvesh.app.services.research.citation_formatter import CitationFormatter


def test_apa_formatting():
    paper = {
        "title": "Attention Is All You Need",
        "authors": ["Ashish Vaswani", "Noam Shazeer", "Niki Parmar"],
        "year": 2017,
        "journal": "Advances in Neural Information Processing Systems",
        "volume": "30",
        "pages": "5998-6008",
        "doi": "10.48550/arxiv.1706.03762",
    }
    apa = CitationFormatter.format_apa(paper)
    assert "Vaswani, A." in apa
    assert "Shazeer, N." in apa
    assert "Parmar, N." in apa
    assert "(2017)." in apa
    assert "Attention Is All You Need." in apa
    assert "Advances in Neural Information Processing Systems, 30, 5998-6008." in apa
    assert "https://doi.org/10.48550/arxiv.1706.03762" in apa


def test_mla_formatting():
    paper = {
        "title": "Deep Residual Learning for Image Recognition",
        "authors": ["Kaiming He", "Xiangyu Zhang", "Shaoqing Ren", "Jian Sun"],
        "year": 2016,
        "journal": "IEEE Conference on Computer Vision and Pattern Recognition",
        "doi": "10.1109/CVPR.2016.90",
    }
    mla = CitationFormatter.format_mla(paper)
    assert "He, Kaiming, et al." in mla
    assert '"Deep Residual Learning for Image Recognition."' in mla
    assert "IEEE Conference on Computer Vision and Pattern Recognition" in mla
    assert "2016" in mla
    assert "https://doi.org/10.1109/cvpr.2016.90" in mla


def test_chicago_formatting():
    paper = {
        "title": "Language Models are Few-Shot Learners",
        "authors": ["Tom Brown", "Benjamin Mann", "Nick Ryder"],
        "year": 2020,
        "journal": "NeurIPS",
        "volume": "33",
        "pages": "1877-1901",
        "doi": "10.48550/arXiv.2005.14165",
    }
    chicago = CitationFormatter.format_chicago(paper)
    assert "Brown, Tom, Benjamin Mann, and Nick Ryder." in chicago
    assert "2020." in chicago
    assert '"Language Models are Few-Shot Learners."' in chicago
    assert "NeurIPS 33: 1877-1901." in chicago


def test_bibtex_formatting():
    paper = {
        "title": "BERT: Pre-training of Deep Bidirectional Transformers for Language Understanding",
        "authors": ["Jacob Devlin", "Ming-Wei Chang", "Kenton Lee", "Kristina Toutanova"],
        "year": 2019,
        "journal": "NAACL",
        "doi": "10.18653/v1/N19-1423",
        "abstract": "We introduce a new language representation model called BERT...",
    }
    bib = CitationFormatter.format_bibtex(paper)
    assert "@article{" in bib
    assert "title = {BERT: Pre-training of Deep Bidirectional Transformers for Language Understanding}" in bib
    assert "author = {Jacob Devlin and Ming-Wei Chang and Kenton Lee and Kristina Toutanova}" in bib
    assert "year = {2019}" in bib
    assert "journal = {NAACL}" in bib
    assert "doi = {10.18653/v1/n19-1423}" in bib
    assert "url = {https://doi.org/10.18653/v1/n19-1423}" in bib


def test_citation_validation():
    complete_paper = {
        "title": "Complete Paper",
        "authors": ["Alice Smith"],
        "year": 2023,
        "journal": "Journal of Science",
        "doi": "10.1000/182",
    }
    res = CitationFormatter.validate_citation_completeness(complete_paper)
    assert res["is_complete"] is True
    assert len(res["missing_fields"]) == 0

    incomplete_paper = {
        "title": "Incomplete Record",
    }
    res2 = CitationFormatter.validate_citation_completeness(incomplete_paper)
    assert res2["is_complete"] is False
    assert "Authors" in res2["missing_fields"]
    assert "Publication Year" in res2["missing_fields"]
    assert "Journal / Venue" in res2["missing_fields"]
    assert "DOI" in res2["missing_fields"]
