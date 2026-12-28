import logging
import shutil
from typing import Any

import fitz  # PyMuPDF

try:
    from PIL import Image
    HAS_PIL = True
except ImportError:
    Image = None  # type: ignore[assignment]
    HAS_PIL = False

try:
    import pytesseract
    HAS_TESSERACT = True
except ImportError:
    pytesseract = None  # type: ignore[assignment]
    HAS_TESSERACT = False

logger = logging.getLogger(__name__)


class OCRService:
    def __init__(self):
        self.is_available = self._check_availability()
        
    def _check_availability(self) -> bool:
        if not HAS_TESSERACT or not HAS_PIL:
            return False
        return shutil.which("tesseract") is not None

    def ocr_page(self, page: fitz.Page) -> str:
        if not self.is_available:
            logger.warning("OCR requested but Tesseract is not available.")
            return ""
        
        try:
            pix = page.get_pixmap(dpi=300)
            img = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
            text = pytesseract.image_to_string(img)
            return text
        except Exception as e:
            logger.error(f"OCR failed for page {page.number}: {e}")
            return ""

    def ocr_image(self, image_path: str) -> str:
        if not self.is_available:
            return ""
        try:
            return pytesseract.image_to_string(Image.open(image_path))
        except Exception as e:
            logger.error(f"OCR failed for image {image_path}: {e}")
            return ""
