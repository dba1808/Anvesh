import fitz
from anvesh.app.services.documents.document_models import BoundingBox, ExtractedReference

class ReferenceDetector:
    def __init__(self):
        pass

    def detect_references(self, page: fitz.Page, page_number: int, blocks: list) -> list[ExtractedReference]:
        references = []
        # Simple heuristic: looking for "[1]" or similar in text blocks
        for b in blocks:
            if len(b) >= 5:
                text = b[4]
                if text.strip().startswith("[") and "]" in text:
                    references.append(ExtractedReference(
                        page_number=page_number,
                        bbox=BoundingBox(b[0], b[1], b[2], b[3]),
                        raw_text=text.strip()
                    ))
        return references
