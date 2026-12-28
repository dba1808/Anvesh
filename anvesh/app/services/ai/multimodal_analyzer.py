import json
import logging
from typing import Any
from anvesh.app.services.ai.openrouter_client import OpenRouterClient
from anvesh.app.services.ai.prompts import FIGURE_ANALYSIS_PROMPT, SYNOPSIS_PROMPT

logger = logging.getLogger(__name__)

class MultimodalAnalyzer:
    def __init__(self, client: OpenRouterClient):
        self.client = client

    async def analyze_figure(self, caption: str, text_context: str) -> dict[str, Any]:
        """Analyze a figure based on its caption and surrounding text."""
        prompt = FIGURE_ANALYSIS_PROMPT.format(caption=caption, text_context=text_context)
        messages = [
            {"role": "system", "content": "You are a research assistant specializing in academic figures."},
            {"role": "user", "content": prompt}
        ]
        
        try:
            # For multimodal, you can extend the message to include an image_url or base64 if needed
            response_text = await self.client.generate(messages)
            # Try to parse JSON output
            return json.loads(response_text)
        except Exception as e:
            logger.error(f"Figure analysis failed: {e}")
            return {"error": str(e), "raw": response_text if 'response_text' in locals() else ""}

    async def generate_synopsis(self, extracted_text: str) -> dict[str, Any]:
        """Generate a structured synopsis of the document."""
        # Trim text to fit context window if needed
        trimmed_text = extracted_text[:100000] # Safe limit
        prompt = SYNOPSIS_PROMPT.format(text=trimmed_text)
        messages = [
            {"role": "system", "content": "You are a scholarly research assistant. Always respond with structured JSON."},
            {"role": "user", "content": prompt}
        ]
        
        try:
            response_text = await self.client.generate(messages)
            return json.loads(response_text)
        except Exception as e:
            logger.error(f"Synopsis generation failed: {e}")
            return {"error": str(e)}
