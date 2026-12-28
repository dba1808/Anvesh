from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

try:
    import pymupdf as fitz
except ImportError:
    import fitz

logger = logging.getLogger(__name__)


class PDFProcessingError(Exception):
    pass


@dataclass(frozen=True)
class ExtractedBlock:
    page_number: int
    block_index: int
    bbox: tuple[float, float, float, float]
    text: str
    block_type: str  # text, heading, table_candidate, image_candidate
    section: str


@dataclass(frozen=True)
class ExtractedPage:
    page_number: int
    text: str
    blocks: list[ExtractedBlock]
    detected_images_count: int
    detected_tables_count: int
    section_heading: str


@dataclass(frozen=True)
class PDFExtractionResult:
    title: str
    authors: str
    page_count: int
    text: str
    first_page_text: str
    abstract: str
    pdf_metadata: dict[str, Any]
    pages: list[ExtractedPage]
    all_blocks: list[ExtractedBlock]
    detected_images_count: int
    detected_tables_count: int
    has_references_section: bool
    warnings: list[str] = field(default_factory=list)


class PDFProcessor:
    """Extracts text, page structures, block bounding boxes, and document inspection signals from PDFs."""

    def extract(self, pdf_path: Path) -> PDFExtractionResult:
        if not pdf_path.exists() or not pdf_path.is_file():
            raise PDFProcessingError("The selected file is not accessible.")
        if pdf_path.suffix.lower() != ".pdf":
            raise PDFProcessingError("The selected file is not a PDF.")

        try:
            document = fitz.open(pdf_path)
        except Exception as exc:
            raise PDFProcessingError("The PDF could not be opened. It may be corrupted or encrypted.") from exc

        try:
            if document.page_count == 0:
                raise PDFProcessingError("The PDF does not contain any pages.")

            metadata = document.metadata or {}
            pages: list[ExtractedPage] = []
            all_blocks: list[ExtractedBlock] = []
            total_images = 0
            total_tables = 0
            has_refs = False
            warnings: list[str] = []

            current_section = "Header"

            for page_idx, page in enumerate(document):
                page_num = page_idx + 1
                page_text = page.get_text("text")

                # Image detection (honest terminology)
                img_list = page.get_images(full=True)
                page_images = len(img_list)
                total_images += page_images

                # Block extraction with bounding boxes (x0, y0, x1, y1)
                raw_blocks = page.get_text("blocks")
                page_blocks: list[ExtractedBlock] = []
                table_candidates = 0

                for b_idx, b in enumerate(raw_blocks):
                    # b: (x0, y0, x1, y1, text, block_no, block_type)
                    if len(b) >= 5:
                        x0, y0, x1, y1 = float(b[0]), float(b[1]), float(b[2]), float(b[3])
                        block_text = str(b[4]).strip()
                        if not block_text:
                            continue

                        # Section heading detection heuristic
                        if len(block_text) < 80 and any(
                            block_text.lower().startswith(prefix)
                            for prefix in ("1.", "2.", "3.", "4.", "5.", "6.", "7.", "8.", "9.", "i.", "ii.", "iii.", "abstract", "introduction", "related work", "method", "experiments", "results", "conclusion", "references")
                        ):
                            current_section = block_text
                            b_type = "heading"
                        elif self._is_table_structure_candidate(block_text):
                            table_candidates += 1
                            b_type = "table_candidate"
                        else:
                            b_type = "text"

                        if "references" in block_text.lower() or "bibliography" in block_text.lower():
                            has_refs = True

                        eb = ExtractedBlock(
                            page_number=page_num,
                            block_index=b_idx,
                            bbox=(x0, y0, x1, y1),
                            text=block_text,
                            block_type=b_type,
                            section=current_section,
                        )
                        page_blocks.append(eb)
                        all_blocks.append(eb)

                total_tables += table_candidates

                pages.append(
                    ExtractedPage(
                        page_number=page_num,
                        text=page_text,
                        blocks=page_blocks,
                        detected_images_count=page_images,
                        detected_tables_count=table_candidates,
                        section_heading=current_section,
                    )
                )

            full_text = "\n".join(p.text for p in pages if p.text).strip()
            first_page_text = pages[0].text if pages else ""

            if not full_text:
                warnings.append("No extractable digital text found. OCR is planned for a later multimodal stage.")
                raise PDFProcessingError("No extractable text was found in this PDF. OCR is planned for a later stage.")

            title = self._clean(metadata.get("title")) or self._infer_title(first_page_text) or pdf_path.stem
            authors = self._clean(metadata.get("author")) or "Unknown"
            abstract = self._extract_abstract(full_text)

            return PDFExtractionResult(
                title=title,
                authors=authors,
                page_count=document.page_count,
                text=full_text,
                first_page_text=first_page_text,
                abstract=abstract,
                pdf_metadata=dict(metadata),
                pages=pages,
                all_blocks=all_blocks,
                detected_images_count=total_images,
                detected_tables_count=total_tables,
                has_references_section=has_refs,
                warnings=warnings,
            )
        finally:
            document.close()

    @staticmethod
    def _is_table_structure_candidate(text: str) -> bool:
        """Heuristic for detecting table-like tabular structures."""
        lines = [line for line in text.splitlines() if line.strip()]
        if len(lines) >= 3:
            # Check for multiple columns indicated by tab or multiple spaces
            tabbed = sum(1 for l in lines if "\t" in l or "  " in l or "|" in l)
            if tabbed / len(lines) >= 0.6:
                return True
            # Numeric density
            digits = sum(1 for c in text if c.isdigit())
            if len(text) > 0 and (digits / len(text)) > 0.25:
                return True
        return False

    @staticmethod
    def _clean(value: str | None) -> str:
        if not value:
            return ""
        cleaned = " ".join(value.replace("\x00", " ").split())
        return "" if cleaned.lower() in {"untitled", "unknown", "none"} else cleaned

    @staticmethod
    def _infer_title(text: str) -> str:
        for line in text.splitlines()[:15]:
            line = " ".join(line.split())
            if 10 <= len(line) <= 200 and not line.lower().startswith(("abstract", "keywords", "doi:", "http", "arxiv:")):
                return line
        return ""

    @staticmethod
    def _extract_abstract(text: str) -> str:
        lower = text.lower()
        start = lower.find("abstract")
        if start == -1:
            return ""
        start += len("abstract")
        while start < len(text) and text[start] in ":.—-\n\r\t ":
            start += 1
        markers = ["\n1 introduction", "\n1. introduction", "\nintroduction", "\nkeywords", "\n1. overview"]
        next_pos = [lower.find(m, start) for m in markers if lower.find(m, start) != -1]
        end = min(next_pos) if next_pos else min(len(text), start + 1800)
        return " ".join(text[start:end].split())[:1800].strip()
