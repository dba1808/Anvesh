import fitz
from typing import Any
from anvesh.app.services.documents.document_models import BoundingBox, ExtractedFigure

class FigureDetector:
    def __init__(self):
        pass

    def detect_figures(self, page: fitz.Page, page_number: int) -> list[ExtractedFigure]:
        figures = []
        for img_info in page.get_image_info(xrefs=True):
            bbox = img_info.get("bbox")
            if bbox:
                figures.append(ExtractedFigure(
                    page_number=page_number,
                    bbox=BoundingBox(bbox[0], bbox[1], bbox[2], bbox[3]),
                    confidence=0.9
                ))
        return figures
