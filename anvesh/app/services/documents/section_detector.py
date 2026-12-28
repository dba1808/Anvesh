import fitz
from anvesh.app.services.documents.document_models import ExtractedSection

class SectionDetector:
    def __init__(self):
        pass

    def detect_sections(self, doc: fitz.Document) -> list[ExtractedSection]:
        sections = []
        toc = doc.get_toc()
        for i, item in enumerate(toc):
            level = item[0]
            title = item[1]
            page_start = item[2]
            
            page_end = toc[i+1][2] if i + 1 < len(toc) else len(doc)
            
            sections.append(ExtractedSection(
                title=title,
                level=level,
                page_start=page_start,
                page_end=page_end
            ))
        return sections
