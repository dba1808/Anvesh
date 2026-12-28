import logging
from typing import Any
import httpx

logger = logging.getLogger(__name__)

class OpenRouterClient:
    def __init__(self, api_key: str, primary_model: str, fallback_models: list[str] = None):
        self.api_key = api_key
        self.primary_model = primary_model
        self.fallback_models = fallback_models or []
        self.base_url = "https://openrouter.ai/api/v1"

    async def generate(self, messages: list[dict], model: str = None) -> str:
        res = await self.generate_async_dict(messages, model)
        return res["content"]

    async def generate_async_dict(self, messages: list[dict], model: str = None) -> dict[str, Any]:
        if not self.api_key:
            raise ValueError("OpenRouter API key is not configured.")

        models_to_try = [model or self.primary_model] + self.fallback_models

        for current_model in models_to_try:
            if not current_model:
                continue
            try:
                logger.info(f"Attempting generation with model: {current_model}")
                async with httpx.AsyncClient() as client:
                    response = await client.post(
                        f"{self.base_url}/chat/completions",
                        headers={
                            "Authorization": f"Bearer {self.api_key}",
                            "HTTP-Referer": "https://github.com/anvesh-research",
                        },
                        json={
                            "model": current_model,
                            "messages": messages,
                        },
                        timeout=30.0
                    )
                    response.raise_for_status()
                    data = response.json()
                    content = data["choices"][0]["message"]["content"]
                    return {"content": content, "model": current_model}
            except Exception as e:
                logger.warning(f"Model {current_model} failed: {e}")

        raise RuntimeError("All configured OpenRouter models failed.")

    def generate_sync(self, messages: list[dict], model: str = None, temperature: float = 0.2) -> dict[str, Any]:
        """Synchronous wrapper for desktop background threads with model fallback."""
        if not self.api_key:
            raise ValueError("OpenRouter API key is not configured.")

        models_to_try = [model or self.primary_model] + self.fallback_models

        for current_model in models_to_try:
            if not current_model:
                continue
            try:
                logger.info(f"Attempting sync generation with model: {current_model}")
                with httpx.Client(timeout=35.0) as client:
                    response = client.post(
                        f"{self.base_url}/chat/completions",
                        headers={
                            "Authorization": f"Bearer {self.api_key}",
                            "HTTP-Referer": "https://github.com/anvesh-research",
                        },
                        json={
                            "model": current_model,
                            "messages": messages,
                            "temperature": temperature,
                        },
                    )
                    response.raise_for_status()
                    data = response.json()
                    content = data["choices"][0]["message"]["content"]
                    return {"content": content, "model": current_model}
            except Exception as e:
                logger.warning(f"Sync model {current_model} failed: {e}")

        raise RuntimeError("All configured OpenRouter models failed.")
