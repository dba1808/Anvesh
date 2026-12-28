from __future__ import annotations

from anvesh.app.database.session import session_scope
from anvesh.app.models.document import Document
from anvesh.app.repositories.document_repository import DocumentRepository


def test_database_document_creation_and_retrieval(test_settings):
    with session_scope() as session:
        repository = DocumentRepository(session)
        repository.create(
            Document(
                id="doc-1",
                title="Graph Retrieval",
                authors="Researcher A, Researcher B",
                filename="graph.pdf",
                file_path="documents/graph.pdf",
                text_path="text/graph.txt",
                page_count=12,
                file_size=100,
                status="Ready",
                source_fingerprint="abc",
                doi="10.1234/test.doi",
                journal="Journal of AI",
                concepts="Knowledge Graphs, GraphRAG",
            )
        )

    with session_scope() as session:
        repo = DocumentRepository(session)
        document = repo.get("doc-1")
        assert document is not None
        assert document.title == "Graph Retrieval"
        assert document.doi == "10.1234/test.doi"
        assert repo.unique_author_count() == 2
        assert "Knowledge Graphs" in repo.unique_concepts()


def test_database_document_search(test_settings):
    with session_scope() as session:
        repository = DocumentRepository(session)
        repository.create(
            Document(
                id="doc-search",
                title="Attention Mechanisms in Deep Learning",
                authors="Vaswani et al.",
                filename="attention.pdf",
                file_path="documents/attention.pdf",
                text_path="",
                page_count=15,
                file_size=200,
                status="Ready",
                source_fingerprint="search-fp",
                doi="10.1234/attention",
                journal="NeurIPS",
                concepts="Transformers, Self-Attention",
            )
        )

    with session_scope() as session:
        repo = DocumentRepository(session)
        results = repo.search("Transformers")
        assert len(results) >= 1
        assert results[0].title == "Attention Mechanisms in Deep Learning"

        results_doi = repo.search("10.1234/attention")
        assert len(results_doi) >= 1


def test_database_document_deletion(test_settings):
    with session_scope() as session:
        repository = DocumentRepository(session)
        repository.create(
            Document(
                id="doc-2",
                title="Delete Me",
                authors="Researcher",
                filename="delete.pdf",
                file_path="documents/delete.pdf",
                text_path="text/delete.txt",
                page_count=1,
                file_size=10,
                status="Ready",
                source_fingerprint="def",
            )
        )
        repository.delete("doc-2")

    with session_scope() as session:
        assert DocumentRepository(session).get("doc-2") is None
