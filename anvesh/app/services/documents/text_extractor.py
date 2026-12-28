from typing import Any
import fitz

class TextExtractor:
    def __init__(self):
        pass
        
    def extract_text(self, page: fitz.Page) -> dict[str, Any]:
        """Extract text blocks and analyze density."""
        text = page.get_text("text")
        blocks = page.get_text("blocks")
        
        # Calculate density
        area = page.rect.width * page.rect.height
        text_length = len(text)
        density = text_length / area if area > 0 else 0
        
        return {
            "text": text,
            "blocks": blocks,
            "density": density,
            "requires_ocr": density < 0.001 and len(page.get_images()) > 0
        }
