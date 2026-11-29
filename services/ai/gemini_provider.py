"""Official Google Gen AI SDK adapter; free-tier model only, with no fallback."""

from __future__ import annotations

import os

from services.ai.base_provider import (
    BaseProvider,
    ProviderConfigurationError,
    ProviderRateLimited,
    ProviderUnavailable,
)

FREE_TIER_MODEL = "gemini-4-hydrogen"


class GeminiProvider(BaseProvider):
    def __init__(self, api_key: str | None = None, model: str | None = None, client=None):
        self.api_key = api_key if api_key is not None else os.getenv("GEMINI_API_KEY", "")
        self.model = model if model is not None else os.getenv("GEMINI_MODEL", FREE_TIER_MODEL)
        if self.model != FREE_TIER_MODEL:
            raise ProviderConfigurationError("Configured Gemini model is not on the approved free-tier allowlist.")
        if not self.api_key:
            raise ProviderConfigurationError("Gemini API is not configured.")
        self._client = client

    def _get_client(self):
        if self._client is None:
            try:
                from google import genai
                from google.genai import types
            except ImportError as exc:
                raise ProviderConfigurationError("Google Gen AI SDK is not installed.") from exc
            self._client = genai.Client(api_key=self.api_key, http_options=types.HttpOptions(timeout=12_000))
        return self._client

    def generate_json(self, prompt: str, schema: dict) -> str:
        if not isinstance(prompt, str) or len(prompt) > 12_000:
            raise ProviderUnavailable("Gemini input exceeded the configured limit.")
        try:
            interaction = self._get_client().interactions.create(
                model=self.model,
                input=prompt,
                response_format={"type": "text", "mime_type": "application/json", "schema": schema},
                generation_config={"max_output_tokens": 700},
                store=False,
                automatic_continuation=False,
            )
            output = getattr(interaction, "output_text", None)
            if not isinstance(output, str) or not output:
                raise ProviderUnavailable("Gemini returned no structured output.")
            return output
        except ProviderConfigurationError:
            raise
        except ProviderUnavailable:
            raise
        except Exception as exc:
            status = getattr(exc, "status_code", None) or getattr(exc, "code", None)
            if status == 429 or "429" in str(status):
                raise ProviderRateLimited("Gemini free-tier quota is temporarily unavailable.") from None
            if isinstance(exc, (TimeoutError,)) or "timeout" in type(exc).__name__.lower():
                raise ProviderUnavailable("Gemini request timed out.") from None
            if status in {401, 403}:
                raise ProviderConfigurationError("Gemini rejected the configured API key or access tier.") from None
            raise ProviderUnavailable("Gemini service is temporarily unavailable.") from None
