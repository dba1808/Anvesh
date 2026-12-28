from __future__ import annotations

import logging
import uuid
from typing import Any, Dict, List, Optional

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from anvesh.app.models.document import Document
from anvesh.app.models.retrieval_models import (
    DocumentChunk,
    ResearchCorpus,
    ResearchCorpusDocument,
)

logger = logging.getLogger(__name__)


class CorpusService:
    """Manages first-class ResearchCorpus entities for grouped research problems."""

    def __init__(self, session: Session) -> None:
        self.session = session

    def create_corpus(
        self, name: str, description: str = "", document_ids: Optional[List[str]] = None
    ) -> ResearchCorpus:
        corpus = ResearchCorpus(
            id=str(uuid.uuid4()),
            name=name.strip(),
            description=description.strip(),
        )
        self.session.add(corpus)
        self.session.flush()

        if document_ids:
            for doc_id in document_ids:
                assoc = ResearchCorpusDocument(
                    id=str(uuid.uuid4()),
                    corpus_id=corpus.id,
                    document_id=doc_id,
                )
                self.session.add(assoc)

        return corpus

    def get_corpus(self, corpus_id: str) -> Optional[ResearchCorpus]:
        return self.session.get(ResearchCorpus, corpus_id)

    def list_corpora(self) -> List[ResearchCorpus]:
        return list(self.session.scalars(select(ResearchCorpus).order_by(ResearchCorpus.name)).all())

    def add_documents_to_corpus(self, corpus_id: str, document_ids: List[str]) -> None:
        for doc_id in document_ids:
            existing = self.session.scalars(
                select(ResearchCorpusDocument).where(
                    ResearchCorpusDocument.corpus_id == corpus_id,
                    ResearchCorpusDocument.document_id == doc_id,
                )
            ).first()
            if not existing:
                assoc = ResearchCorpusDocument(
                    id=str(uuid.uuid4()),
                    corpus_id=corpus_id,
                    document_id=doc_id,
                )
                self.session.add(assoc)

    def remove_documents_from_corpus(self, corpus_id: str, document_ids: List[str]) -> None:
        self.session.execute(
            delete(ResearchCorpusDocument).where(
                ResearchCorpusDocument.corpus_id == corpus_id,
                ResearchCorpusDocument.document_id.in_(document_ids),
            )
        )

    def delete_corpus(self, corpus_id: str) -> None:
        corpus = self.session.get(ResearchCorpus, corpus_id)
        if corpus:
            self.session.delete(corpus)

    def get_corpus_documents(self, corpus_id: str) -> List[Document]:
        subquery = select(ResearchCorpusDocument.document_id).where(
            ResearchCorpusDocument.corpus_id == corpus_id
        )
        return list(self.session.scalars(select(Document).where(Document.id.in_(subquery))).all())

    def get_corpus_stats(self, corpus_id: str) -> Dict[str, Any]:
        corpus = self.session.get(ResearchCorpus, corpus_id)
        if not corpus:
            return {"document_count": 0, "chunk_count": 0}

        doc_subquery = select(ResearchCorpusDocument.document_id).where(
            ResearchCorpusDocument.corpus_id == corpus_id
        )
        doc_count = self.session.scalar(
            select(func.count(ResearchCorpusDocument.id)).where(ResearchCorpusDocument.corpus_id == corpus_id)
        ) or 0

        chunk_count = self.session.scalar(
            select(func.count(DocumentChunk.id)).where(DocumentChunk.document_id.in_(doc_subquery))
        ) or 0

        return {
            "corpus_id": corpus.id,
            "name": corpus.name,
            "description": corpus.description,
            "document_count": doc_count,
            "chunk_count": chunk_count,
        }
