from __future__ import annotations

import hashlib
import json
import re
import uuid
from typing import Dict, List, Optional, Tuple

from sqlalchemy import select
from sqlalchemy.orm import Session

from anvesh.app.models.document import Document
from anvesh.app.models.document_intelligence import (
    DetectedEquation,
    DetectedFigure,
    DetectedTable,
)
from anvesh.app.models.document_page import DocumentBlock, DocumentPage
from anvesh.app.models.retrieval_models import DocumentChunk

_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9\[\(\"'])")


class ResearchEntityExtractor:
    """Extracts normalized research signals (methods, models, datasets, metrics, tasks)."""

    METHOD_PATTERNS = [
        r"\b(?:ResNet(?:-\d+)?|VGG(?:-\d+)?|DenseNet(?:-\d+)?|Inception(?:-v\d+)?)\b",
        r"\b(?:ViT(?:-[B|L|H]/\d+)?|Vision\s+Transformer|Transformer|BERT|RoBERTa|GPT(?:-\d+)?)\b",
        r"\b(?:CNN|RNN|LSTM|GRU|GCN|GAT|U-Net|GAN|Diffusion\s+Model|DDPM)\b",
        r"\b(?:SVM|Random\s+Forest|XGBoost|LightGBM|k-NN|MLP|SRM|ELA|PRNU)\b",
        r"\b(?:Dual-Branch|Multi-Scale|Attention\s+Mechanism|Self-Attention|Cross-Attention|FAISS|BM25|FTS5|RRF)\b",
    ]

    DATASET_PATTERNS = [
        r"\b(?:CASIA(?:\s*v?\d+(?:\.\d+)?)?|Columbia|NIST(?:\s*\d+)?|CoMoFoD|COVERAGE|IMD2020|DEFACTO)\b",
        r"\b(?:ImageNet(?:-1k|-21k)?|COCO|Pascal\s+VOC|CelebA|FFHQ)\b",
        r"\b(?:MNIST|CIFAR-10|CIFAR-100|GLUE|SQuAD|WikiText|MS\s*MARCO|BEIR)\b",
    ]

    METRIC_PATTERNS = [
        r"\b(?:AUC|ROC-AUC|F1(?:-score)?|Accuracy|Precision|Recall|Specificity)\b",
        r"\b(?:SSIM|PSNR|MAE|MSE|RMSE|mAP|EER|BLEU|ROUGE|Perplexity|MRR|nDCG)\b",
        r"\b(?:Top-1|Top-5|IOU|mIOU|Dice\s+Score|MCC)\b",
    ]

    TASK_PATTERNS = [
        r"\b(?:Image\s+Forgery\s+Detection|Splicing\s+Detection|Copy-Move\s+Detection|Inpainting\s+Detection)\b",
        r"\b(?:Object\s+Detection|Image\s+Classification|Semantic\s+Segmentation)\b",
        r"\b(?:Face\s+Anti-Spoofing|Deepfake\s+Detection|Text\s+Classification)\b",
        r"\b(?:Question\s+Answering|Machine\s+Translation|Named\s+Entity\s+Recognition|Information\s+Retrieval)\b",
    ]

    def extract_signals(self, text: str) -> Dict[str, List[str]]:
        signals: Dict[str, List[str]] = {
            "methods": [],
            "datasets": [],
            "metrics": [],
            "tasks": [],
        }
        for pat in self.METHOD_PATTERNS:
            signals["methods"].extend(re.findall(pat, text, re.IGNORECASE))
        for pat in self.DATASET_PATTERNS:
            signals["datasets"].extend(re.findall(pat, text, re.IGNORECASE))
        for pat in self.METRIC_PATTERNS:
            signals["metrics"].extend(re.findall(pat, text, re.IGNORECASE))
        for pat in self.TASK_PATTERNS:
            signals["tasks"].extend(re.findall(pat, text, re.IGNORECASE))

        for k in signals:
            seen = set()
            deduped = []
            for item in signals[k]:
                canonical = item.strip()
                if canonical.lower() not in seen:
                    seen.add(canonical.lower())
                    deduped.append(canonical)
            signals[k] = deduped
        return signals


def classify_source_type(section_path: str, default: str = "paragraph") -> str:
    """Classify academic chunk content type from its section heading."""
    lower = (section_path or "").lower()
    if not lower:
        return default
    if "abstract" in lower:
        return "abstract"
    if re.search(r"\b(?:references?|bibliography|works cited)\b", lower):
        return "reference"
    if any(k in lower for k in ("method", "approach", "framework", "proposed", "architecture", "algorithm", "model")):
        return "methodology"
    if any(k in lower for k in ("experiment", "result", "evaluation", "ablation", "benchmark", "performance")):
        return "results_discussion"
    if any(k in lower for k in ("conclusion", "future work", "limitation", "summary")):
        return "conclusion"
    if any(k in lower for k in ("discussion", "analysis")):
        return "results_discussion"
    if any(k in lower for k in ("introduction", "background", "related work", "preliminar")):
        return "introduction"
    return default


class ChunkingEngine:
    """
    Structure-aware chunking engine for academic documents.

    Preserves document ID, version, page number, section path, chunk index,
    character offsets (within page/block sequence), bounding boxes, content type,
    bidirectional links, and extracted research entity signals.
    """

    def __init__(
        self,
        target_tokens: int = 550,
        overlap_tokens: int = 90,
        min_chunk_chars: int = 25,
    ) -> None:
        self.target_tokens = max(80, int(target_tokens))
        self.overlap_tokens = max(0, min(int(overlap_tokens), self.target_tokens // 2))
        self.min_chunk_chars = max(10, int(min_chunk_chars))
        self.entity_extractor = ResearchEntityExtractor()

    def generate_fingerprint(self, document_id: str, page_number: int, section_path: str, text: str) -> str:
        content = f"{document_id}:{page_number}:{section_path}:{text.strip()}"
        return hashlib.sha256(content.encode("utf-8")).hexdigest()

    def estimate_tokens(self, text: str) -> int:
        # Subword-aware heuristic (~1.3x whitespace tokens for academic prose)
        words = len(text.split())
        if words == 0:
            return 0
        return max(1, int(round(words * 1.25)))

    def _split_long_text(self, text: str) -> List[Tuple[str, int, int]]:
        """
        Split oversized text along sentence boundaries while maintaining overlap_tokens.
        Returns list of (chunk_text, char_start, char_end).
        """
        clean = text.strip()
        if not clean:
            return []
        if self.estimate_tokens(clean) <= self.target_tokens:
            return [(clean, 0, len(clean))]

        sentences = _SENTENCE_SPLIT_RE.split(clean)
        # If text has no sentence punctuation (e.g., dense list or reference block), fall back to line/word split
        if len(sentences) == 1:
            words = clean.split()
            word_target = max(40, int(self.target_tokens / 1.25))
            word_overlap = max(0, int(self.overlap_tokens / 1.25))
            out: List[Tuple[str, int, int]] = []
            start = 0
            cursor_pos = 0
            while start < len(words):
                end = min(len(words), start + word_target)
                piece = " ".join(words[start:end])
                pos = clean.find(piece[: min(30, len(piece))], cursor_pos)
                c_start = pos if pos >= 0 else cursor_pos
                c_end = c_start + len(piece)
                out.append((piece, c_start, min(c_end, len(clean))))
                if end >= len(words):
                    break
                start = max(start + 1, end - word_overlap)
                cursor_pos = c_start
            return out

        pieces: List[Tuple[str, int, int]] = []
        buf: List[str] = []
        buf_tokens = 0
        buf_start = 0
        running_pos = 0

        for sent in sentences:
            s_text = sent.strip()
            if not s_text:
                continue
            found_at = clean.find(s_text, running_pos)
            s_start = found_at if found_at >= 0 else running_pos
            s_end = s_start + len(s_text)
            running_pos = s_end

            s_tokens = self.estimate_tokens(s_text)
            if buf and buf_tokens + s_tokens > self.target_tokens:
                combined = " ".join(buf)
                pieces.append((combined, buf_start, buf_start + len(combined)))

                # Build overlap tail from trailing sentences
                overlap_buf: List[str] = []
                overlap_tok = 0
                for prev in reversed(buf):
                    pt = self.estimate_tokens(prev)
                    if overlap_tok + pt > self.overlap_tokens and overlap_buf:
                        break
                    overlap_buf.insert(0, prev)
                    overlap_tok += pt
                buf = overlap_buf
                buf_tokens = overlap_tok
                if buf:
                    o_pos = clean.find(buf[0], max(0, s_start - len(" ".join(buf)) - 20))
                    buf_start = o_pos if o_pos >= 0 else s_start
                else:
                    buf_start = s_start

            if not buf:
                buf_start = s_start
            buf.append(s_text)
            buf_tokens += s_tokens

        if buf:
            combined = " ".join(buf)
            pieces.append((combined, buf_start, min(len(clean), buf_start + len(combined))))

        return pieces

    def _make_chunk(
        self,
        document_id: str,
        document_version: str,
        page_number: int,
        section_path: str,
        source_type: str,
        text: str,
        bbox: Optional[List[float]] = None,
        evidence_id: Optional[str] = None,
        char_start: Optional[int] = None,
        char_end: Optional[int] = None,
        extraction_metadata: Optional[Dict] = None,
    ) -> DocumentChunk:
        fp = self.generate_fingerprint(document_id, page_number, section_path, text)
        signals = self.entity_extractor.extract_signals(text)
        return DocumentChunk(
            id=str(uuid.uuid4()),
            document_id=document_id,
            document_version=document_version or "v1",
            page_number=max(1, int(page_number or 1)),
            section_id=None,
            section_path=section_path or f"Page {page_number or 1}",
            evidence_id=evidence_id,
            source_type=source_type,
            text=text,
            token_count=self.estimate_tokens(text),
            bbox_json=json.dumps(bbox or []),
            char_start=char_start,
            char_end=char_end,
            fingerprint=fp,
            entity_signals_json=json.dumps(signals),
            extraction_metadata_json=json.dumps(extraction_metadata or {}),
        )

    def chunk_document(self, session: Session, document_id: str) -> List[DocumentChunk]:
        """Create structure-aware, provenance-preserving chunks for a document."""
        doc = session.get(Document, document_id)
        if not doc:
            return []

        doc_version = getattr(doc, "document_version", None) or "v1"
        chunks: List[DocumentChunk] = []

        # 1. Abstract chunk
        if doc.abstract and len(doc.abstract.strip()) >= self.min_chunk_chars:
            abs_text = doc.abstract.strip()
            chunks.append(
                self._make_chunk(
                    document_id=document_id,
                    document_version=doc_version,
                    page_number=1,
                    section_path="Abstract",
                    source_type="abstract",
                    text=abs_text,
                    char_start=0,
                    char_end=len(abs_text),
                    extraction_metadata={"source": "document_abstract"},
                )
            )

        # 2. Figures (captions + optional AI insight)
        figures = session.scalars(
            select(DetectedFigure)
            .where(DetectedFigure.document_id == document_id)
            .order_by(DetectedFigure.page_number, DetectedFigure.id)
        ).all()
        for fig in figures:
            if fig.caption and len(fig.caption.strip()) > 10:
                text = f"Figure {fig.figure_number}: {fig.caption.strip()}"
                if fig.ai_analysis_json and fig.ai_analysis_json != "{}":
                    try:
                        ai_data = json.loads(fig.ai_analysis_json)
                        if "key_message" in ai_data:
                            text += f"\nKey Insight: {ai_data['key_message']}"
                    except Exception:
                        pass
                chunks.append(
                    self._make_chunk(
                        document_id=document_id,
                        document_version=doc_version,
                        page_number=fig.page_number,
                        section_path=f"Figure {fig.figure_number}",
                        source_type="figure_caption",
                        text=text,
                        bbox=[fig.bbox_x0, fig.bbox_y0, fig.bbox_x1, fig.bbox_y1],
                        evidence_id=f"fig_{fig.id}",
                        extraction_metadata={"figure_number": fig.figure_number},
                    )
                )

        # 3. Tables (caption + structured rows)
        tables = session.scalars(
            select(DetectedTable)
            .where(DetectedTable.document_id == document_id)
            .order_by(DetectedTable.page_number, DetectedTable.id)
        ).all()
        for tbl in tables:
            content_parts = []
            if tbl.caption:
                content_parts.append(f"Table {tbl.table_number}: {tbl.caption.strip()}")
            if tbl.extracted_data_json and tbl.extracted_data_json != "{}":
                try:
                    grid = json.loads(tbl.extracted_data_json)
                    if isinstance(grid, list):
                        rows_str = [" | ".join(str(cell) for cell in row) for row in grid[:25]]
                        content_parts.append("\n".join(rows_str))
                except Exception:
                    pass
            text = "\n".join(content_parts).strip()
            if len(text) > 15:
                chunks.append(
                    self._make_chunk(
                        document_id=document_id,
                        document_version=doc_version,
                        page_number=tbl.page_number,
                        section_path=f"Table {tbl.table_number}",
                        source_type="table_content",
                        text=text,
                        bbox=[tbl.bbox_x0, tbl.bbox_y0, tbl.bbox_x1, tbl.bbox_y1],
                        evidence_id=f"tbl_{tbl.id}",
                        extraction_metadata={"table_number": tbl.table_number},
                    )
                )

        # 4. Equations
        equations = session.scalars(
            select(DetectedEquation)
            .where(DetectedEquation.document_id == document_id)
            .order_by(DetectedEquation.page_number, DetectedEquation.id)
        ).all()
        for eq in equations:
            if eq.extracted_text and len(eq.extracted_text.strip()) > 3:
                text = f"Equation ({eq.equation_number}): {eq.extracted_text.strip()}"
                chunks.append(
                    self._make_chunk(
                        document_id=document_id,
                        document_version=doc_version,
                        page_number=eq.page_number,
                        section_path=f"Equation {eq.equation_number}",
                        source_type="equation",
                        text=text,
                        bbox=[eq.bbox_x0, eq.bbox_y0, eq.bbox_x1, eq.bbox_y1],
                        evidence_id=f"eq_{eq.id}",
                        extraction_metadata={"equation_number": eq.equation_number},
                    )
                )

        # 5. Body text: prefer block-level bboxes, fall back to DocumentPages
        blocks = session.scalars(
            select(DocumentBlock)
            .where(DocumentBlock.document_id == document_id)
            .order_by(DocumentBlock.page_number, DocumentBlock.block_index)
        ).all()

        if blocks:
            chunks.extend(self._chunk_blocks(document_id, doc_version, list(blocks)))
        else:
            pages = session.scalars(
                select(DocumentPage)
                .where(DocumentPage.document_id == document_id)
                .order_by(DocumentPage.page_number)
            ).all()
            chunks.extend(self._chunk_pages(document_id, doc_version, list(pages)))

        # 6. Deduplicate exact duplicate fingerprints (e.g., identical header/footer repeats)
        seen_fps = set()
        unique_chunks: List[DocumentChunk] = []
        for c in chunks:
            if c.fingerprint in seen_fps:
                continue
            seen_fps.add(c.fingerprint)
            unique_chunks.append(c)

        # 7. Assign chunk_index and bidirectional links
        for i, chunk in enumerate(unique_chunks):
            chunk.chunk_index = i
            chunk.previous_chunk_id = unique_chunks[i - 1].id if i > 0 else None
            chunk.next_chunk_id = unique_chunks[i + 1].id if i < len(unique_chunks) - 1 else None

        return unique_chunks

    def _chunk_blocks(
        self, document_id: str, doc_version: str, blocks: List[DocumentBlock]
    ) -> List[DocumentChunk]:
        out: List[DocumentChunk] = []
        current_group: List[DocumentBlock] = []
        current_tokens = 0
        current_section = ""

        def _flush(group: List[DocumentBlock]) -> None:
            if not group:
                return
            combined = "\n".join(b.text.strip() for b in group if b.text and b.text.strip())
            if len(combined) < self.min_chunk_chars:
                return
            page_number = group[0].page_number
            section_path = (group[0].section or "").strip() or f"Page {page_number}"
            source_type = classify_source_type(section_path, default="paragraph")
            bbox = [
                min(b.bbox_x0 for b in group),
                min(b.bbox_y0 for b in group),
                max(b.bbox_x1 for b in group),
                max(b.bbox_y1 for b in group),
            ]
            meta = {
                "source": "document_blocks",
                "block_count": len(group),
                "page_span": [group[0].page_number, group[-1].page_number],
            }
            for piece_text, c_start, c_end in self._split_long_text(combined):
                if len(piece_text.strip()) < self.min_chunk_chars:
                    continue
                out.append(
                    self._make_chunk(
                        document_id=document_id,
                        document_version=doc_version,
                        page_number=page_number,
                        section_path=section_path,
                        source_type=source_type,
                        text=piece_text,
                        bbox=bbox,
                        evidence_id=f"blk_{group[0].id}",
                        char_start=c_start,
                        char_end=c_end,
                        extraction_metadata=meta,
                    )
                )

        for b in blocks:
            b_text = (b.text or "").strip()
            if not b_text or len(b_text) < 12:
                continue

            b_sec = (b.section or "").strip()
            b_tokens = self.estimate_tokens(b_text)

            # Flush on explicit section transition so headings/sections stay cleanly separated
            section_changed = (
                bool(current_group)
                and bool(b_sec)
                and bool(current_section)
                and b_sec.lower() != current_section.lower()
                and current_tokens >= 60
            )
            if section_changed:
                _flush(current_group)
                current_group = [b]
                current_tokens = b_tokens
                current_section = b_sec
                continue

            if current_group and current_tokens + b_tokens > self.target_tokens:
                _flush(current_group)
                # Keep trailing block as overlap only if same section and within overlap budget
                tail = current_group[-1]
                tail_tok = self.estimate_tokens(tail.text)
                if len(current_group) > 1 and tail_tok <= self.overlap_tokens and (
                    (tail.section or "").lower() == b_sec.lower()
                ):
                    current_group = [tail, b]
                    current_tokens = tail_tok + b_tokens
                else:
                    current_group = [b]
                    current_tokens = b_tokens
                current_section = b_sec or current_section
            else:
                current_group.append(b)
                current_tokens += b_tokens
                if b_sec:
                    current_section = b_sec

        _flush(current_group)
        return out

    def _chunk_pages(
        self, document_id: str, doc_version: str, pages: List[DocumentPage]
    ) -> List[DocumentChunk]:
        out: List[DocumentChunk] = []
        for p in pages:
            page_text = (p.text or "").strip()
            if not page_text:
                continue
            section_path = (p.section_heading or "").strip() or f"Page {p.page_number}"
            source_type = classify_source_type(section_path, default="paragraph")
            paragraphs = [para.strip() for para in re.split(r"\n\s*\n", page_text) if len(para.strip()) >= self.min_chunk_chars]
            if not paragraphs:
                paragraphs = [page_text] if len(page_text) >= self.min_chunk_chars else []

            buf: List[str] = []
            buf_tokens = 0
            page_cursor = 0

            def _emit(para_text: str) -> None:
                nonlocal page_cursor
                found = page_text.find(para_text[: min(40, len(para_text))], page_cursor)
                base_start = found if found >= 0 else page_cursor
                for piece, rel_s, rel_e in self._split_long_text(para_text):
                    if len(piece.strip()) < self.min_chunk_chars:
                        continue
                    out.append(
                        self._make_chunk(
                            document_id=document_id,
                            document_version=doc_version,
                            page_number=p.page_number,
                            section_path=section_path,
                            source_type=source_type,
                            text=piece,
                            char_start=base_start + rel_s,
                            char_end=base_start + rel_e,
                            extraction_metadata={"source": "document_pages"},
                        )
                    )
                page_cursor = base_start + len(para_text)

            for para in paragraphs:
                p_tokens = self.estimate_tokens(para)
                if buf and buf_tokens + p_tokens > self.target_tokens:
                    _emit("\n\n".join(buf))
                    # Carry last paragraph as overlap if small enough
                    last_tok = self.estimate_tokens(buf[-1])
                    if last_tok <= self.overlap_tokens:
                        buf = [buf[-1], para]
                        buf_tokens = last_tok + p_tokens
                    else:
                        buf = [para]
                        buf_tokens = p_tokens
                else:
                    buf.append(para)
                    buf_tokens += p_tokens

            if buf:
                _emit("\n\n".join(buf))
        return out
