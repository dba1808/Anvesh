import fitz
from typing import Any

class LayoutAnalyzer:
    def __init__(self):
        pass

    def analyze_layout(self, page: fitz.Page, blocks: list) -> dict[str, Any]:
        """Analyze page layout to detect columns, headers, and footers."""
        columns = self._detect_columns(blocks, page.rect.width)
        return {
            "columns": columns,
            "has_header": self._check_header(blocks, page.rect.height),
            "has_footer": self._check_footer(blocks, page.rect.height)
        }
        
    def _detect_columns(self, blocks: list, width: float) -> int:
        if not blocks:
            return 1
        # Simple heuristic based on block x-coordinates
        x_centers = [(b[0] + b[2]) / 2 for b in blocks if len(b) >= 4]
        if not x_centers:
            return 1
            
        left_blocks = sum(1 for x in x_centers if x < width / 2)
        right_blocks = sum(1 for x in x_centers if x > width / 2)
        
        if left_blocks > 5 and right_blocks > 5:
            return 2
        return 1

    def _check_header(self, blocks: list, height: float) -> bool:
        if not blocks:
            return False
        # Block y0 < 10% of page height
        for b in blocks:
            if len(b) >= 4 and b[1] < height * 0.1:
                return True
        return False

    def _check_footer(self, blocks: list, height: float) -> bool:
        if not blocks:
            return False
        # Block y1 > 90% of page height
        for b in blocks:
            if len(b) >= 4 and b[3] > height * 0.9:
                return True
        return False
