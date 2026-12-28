import pytest
from anvesh.app.database.session import session_scope
from anvesh.app.models.document import Document
from anvesh.app.repositories.document_repository import DocumentRepository


def test_collections_and_paper_assignment(test_settings):
    with session_scope() as session:
        repo = DocumentRepository(session)
        doc = Document(
            id="doc-123",
            title="GraphRAG Paper",
            authors="John Doe",
            filename="paper.pdf",
            file_path="",
            text_path="",
            source_fingerprint="fp123",
        )
        repo.create(doc)

        # Create collections
        c1 = repo.get_or_create_collection("GraphRAG", "Graph RAG research")
        c2 = repo.get_or_create_collection("Thesis", "Thesis sources")

        repo.assign_paper_to_collection("doc-123", c1.id)
        repo.assign_paper_to_collection("doc-123", c2.id)

        # Query assigned collections
        colls = repo.get_paper_collections("doc-123")
        assert len(colls) == 2
        names = {c.name for c in colls}
        assert "GraphRAG" in names
        assert "Thesis" in names

        # Query papers in collection
        papers = repo.get_papers_in_collection(c1.id)
        assert len(papers) == 1
        assert papers[0].title == "GraphRAG Paper"


def test_reading_status_and_priority_updates(test_settings):
    with session_scope() as session:
        repo = DocumentRepository(session)
        doc = Document(
            id="doc-456",
            title="Status Test Paper",
            authors="Alice",
            filename="test.pdf",
            file_path="",
            text_path="",
            source_fingerprint="fp456",
        )
        repo.create(doc)

        # Default values
        assert doc.reading_status == "Unread"
        assert doc.priority == "Medium"

        repo.update_reading_status("doc-456", "Reading")
        repo.update_priority("doc-456", "High")

        updated = repo.get("doc-456")
        assert updated.reading_status == "Reading"
        assert updated.priority == "High"


def test_non_destructive_user_metadata_edits(test_settings):
    with session_scope() as session:
        repo = DocumentRepository(session)
        doc = Document(
            id="doc-789",
            title="Original Extracted Title",
            authors="Initial Author",
            filename="doc.pdf",
            file_path="",
            text_path="",
            source_fingerprint="fp789",
        )
        repo.create(doc)

        # Perform manual correction
        repo.update_metadata_field("doc-789", "title", "Corrected Final Title")

        updated_doc = repo.get("doc-789")
        assert updated_doc.title == "Corrected Final Title"

        # Check provenance records
        prov = repo.get_metadata_provenance("doc-789")
        assert len(prov) == 1
        assert prov[0].source == "User edited"
        assert prov[0].confidence == "High"
        assert prov[0].value == "Corrected Final Title"
