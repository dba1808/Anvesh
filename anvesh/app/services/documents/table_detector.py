import fitz
from typing import Any
from anvesh.app.services.documents.document_models import BoundingBox, ExtractedTable

class TableDetector:
    def __init__(self):
        pass

    def detect_tables(self, page: fitz.Page, page_number: int) -> list[ExtractedTable]:
        tables = []
        try:
            tabs = page.find_tables()
            for tab in tabs:
                bbox = tab.bbox
                tables.append(ExtractedTable(
                    page_number=page_number,
                    bbox=BoundingBox(bbox[0], bbox[1], bbox[2], bbox[3]),
                    structured_data=tab.extract()
                ))
        except Exception:
            pass
        return tables
