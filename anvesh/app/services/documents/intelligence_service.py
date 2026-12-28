import fitz
import logging
from typing import Any
from anvesh.app.services.documents.document_models import DocumentIntelligenceResult
from anvesh.app.services.documents.ocr_service import OCRService
from anvesh.app.services.documents.text_extractor import TextExtractor
from anvesh.app.services.documents.layout_analyzer import LayoutAnalyzer
from anvesh.app.services.documents.figure_detector import FigureDetector
from anvesh.app.services.documents.table_detector import TableDetector
from anvesh.app.services.documents.section_detector import SectionDetector
from anvesh.app.services.documents.reference_detector import ReferenceDetector
from anvesh.app.services.documents.document_quality import DocumentQuality

logger = logging.getLogger(__name__)

class IntelligenceService:
    def __init__(self):
        self.ocr_service = OCRService()
        self.text_extractor = TextExtractor()
        self.layout_analyzer = LayoutAnalyzer()
        self.figure_detector = FigureDetector()
        self.table_detector = TableDetector()
        self.section_detector = SectionDetector()
        self.reference_detector = ReferenceDetector()
        self.document_quality = DocumentQuality()

    def process_document(self, document_id: str, file_path: str, processing_mode: str = "Standard") -> DocumentIntelligenceResult:
        logger.info(f"Starting intelligence pipeline for {document_id}")
        result = DocumentIntelligenceResult(document_id=document_id, processing_mode=processing_mode)
        
        try:
            doc = fitz.open(file_path)
            
            result.sections = self.section_detector.detect_sections(doc)
            
            for page_num in range(len(doc)):
                page = doc[page_num]
                
                # Extract text & layout
                ext_data = self.text_extractor.extract_text(page)
                if ext_data["requires_ocr"]:
                    ext_data["text"] = self.ocr_service.ocr_page(page)
                
                # Detect multimodal elements
                result.figures.extend(self.figure_detector.detect_figures(page, page_num + 1))
                result.tables.extend(self.table_detector.detect_tables(page, page_num + 1))
                result.references.extend(self.reference_detector.detect_references(page, page_num + 1, ext_data["blocks"]))
                
            result.quality_scores = self.document_quality.calculate_scores(result)
            doc.close()
        except Exception as e:
            logger.error(f"Intelligence processing failed: {e}")
            result.diagnostics.append(str(e))
            
        return result
