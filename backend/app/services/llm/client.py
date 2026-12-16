import json
import logging
import re
from typing import TypeVar

import httpx
from pydantic import BaseModel, ValidationError

from app.core.config import Settings, get_settings

logger = logging.getLogger(__name__)
T = TypeVar("T", bound=BaseModel)

GEMINI_GENERATION_FALLBACKS = (
    "gemini-3.5-flash-lite",
    "gemini-3.1-flash-lite-preview",
    "gemini-3-flash-preview",
    "gemini-flash-latest",
)
GEMINI_EMBEDDING_FALLBACKS = ("gemini-embedding-001",)


class LLMNotConfiguredError(Exception):
    """Raised when no LLM API key is configured."""


class LLMRequestError(Exception):
    """Raised when an LLM request fails or returns invalid structured output."""


class LLMModelNotFoundError(LLMRequestError):
    """Raised when the requested LLM or embedding model returns HTTP 404."""


class LLMServiceUnavailableError(LLMRequestError):
    """Raised when the LLM provider returns HTTP 503 temporary overload."""


class LLMInvalidRequestError(LLMRequestError):
    """Raised when the LLM provider returns HTTP 400 invalid argument."""


def _strip_json_fences(raw: str) -> str:
    cleaned = raw.strip()
    fence_match = re.match(r"^```(?:json)?\s*\n(.*?)\n```$", cleaned, re.DOTALL | re.IGNORECASE)
    if fence_match:
        return fence_match.group(1).strip()
    return cleaned


class LLMClient:
    """Provider-agnostic structured JSON LLM client (Gemini & OpenAI-compatible)."""

    def __init__(
        self,
        settings: Settings | None = None,
        http_client: httpx.Client | None = None,
    ) -> None:
        self.settings = settings or get_settings()
        self._http_client = http_client
        self._deprecated_models: set[str] = set()

    @property
    def is_configured(self) -> bool:
        return bool(self.settings.llm_api_key and self.settings.llm_api_key.strip())

    def _sanitize_text(self, text: str) -> str:
        """Redact API keys and auth tokens so credentials never appear in logs or errors."""
        sanitized = text
        for secret in (self.settings.llm_api_key, getattr(self.settings, "gemini_api_key", "")):
            if secret and secret.strip():
                sanitized = sanitized.replace(secret.strip(), "[REDACTED]")
        sanitized = re.sub(r"([?&]key=)[^&\s]+", r"\1[REDACTED]", sanitized)
        sanitized = re.sub(r"(Bearer\s+)[^\s\"']+", r"\1[REDACTED]", sanitized, flags=re.IGNORECASE)
        return sanitized

    def _post_json(self, url: str, headers: dict[str, str], payload: dict) -> dict:
        try:
            if self._http_client is not None:
                response = self._http_client.post(
                    url,
                    headers=headers,
                    json=payload,
                    timeout=self.settings.llm_timeout_seconds,
                )
            else:
                with httpx.Client(timeout=self.settings.llm_timeout_seconds) as client:
                    response = client.post(url, headers=headers, json=payload)
        except httpx.TimeoutException as exc:
            raise LLMRequestError(
                f"LLM provider request timed out after {self.settings.llm_timeout_seconds}s."
            ) from exc
        except httpx.RequestError as exc:
            detail = self._sanitize_text(str(exc))
            raise LLMRequestError(
                f"Network error communicating with LLM provider: {detail}"
            ) from exc

        if response.status_code >= 400:
            snippet = self._sanitize_text(response.text[:300])
            if response.status_code == 400:
                raise LLMInvalidRequestError(
                    f"LLM provider rejected request parameters (HTTP 400): {snippet}"
                )
            if response.status_code in (401, 403):
                raise LLMRequestError(
                    f"Invalid or unauthorized LLM API key (HTTP {response.status_code}). Check LLM_API_KEY in backend/.env."
                )
            if response.status_code == 429:
                raise LLMRequestError(
                    "LLM provider rate limit or quota exceeded (HTTP 429). Please wait or verify API quota."
                )
            if response.status_code == 404:
                raise LLMModelNotFoundError(
                    f"Configured LLM model was not found or is unavailable on the provider API (HTTP 404): {snippet}"
                )
            if response.status_code == 503:
                raise LLMServiceUnavailableError(
                    f"LLM provider is temporarily unavailable (HTTP 503): {snippet}"
                )
            if response.status_code >= 500:
                raise LLMRequestError(
                    f"LLM provider service unavailable (HTTP {response.status_code}): {snippet}"
                )
            raise LLMRequestError(
                f"LLM provider returned HTTP {response.status_code}: {snippet}"
            )
        return response.json()

    def _gemini_headers(self) -> dict[str, str]:
        return {
            "Content-Type": "application/json",
            "x-goog-api-key": self.settings.llm_api_key.strip(),
        }

    def _call_gemini(
        self,
        system_prompt: str,
        user_prompt: str,
        response_json_schema: dict | None = None,
    ) -> str:
        base = self.settings.llm_base_url.rstrip("/") or "https://generativelanguage.googleapis.com"
        gen_config: dict = {
            "temperature": 0.1,
            "maxOutputTokens": 4096,
            "responseMimeType": "application/json",
        }
        if response_json_schema is not None:
            gen_config["responseJsonSchema"] = response_json_schema

        payload = {
            "systemInstruction": {"parts": [{"text": system_prompt}]},
            "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
            "generationConfig": gen_config,
        }
        candidates = [
            m
            for m in (
                [self.settings.llm_model]
                + [fb for fb in GEMINI_GENERATION_FALLBACKS if fb != self.settings.llm_model]
            )
            if m not in self._deprecated_models
        ]

        last_err: LLMRequestError | None = None
        data: dict | None = None
        for model_name in candidates:
            url = f"{base}/v1beta/models/{model_name}:generateContent"
            try:
                try:
                    data = self._post_json(url, self._gemini_headers(), payload)
                except LLMInvalidRequestError as exc:
                    if "responseJsonSchema" in gen_config:
                        logger.info(
                            "Gemini model '%s' rejected responseJsonSchema; retrying with responseMimeType only.",
                            model_name,
                        )
                        fallback_cfg = {k: v for k, v in gen_config.items() if k != "responseJsonSchema"}
                        fallback_payload = {**payload, "generationConfig": fallback_cfg}
                        data = self._post_json(url, self._gemini_headers(), fallback_payload)
                    else:
                        raise exc
                if model_name != self.settings.llm_model:
                    logger.info(
                        "Configured Gemini model '%s' unavailable; succeeded with fallback '%s'.",
                        self.settings.llm_model,
                        model_name,
                    )
                break
            except LLMModelNotFoundError as exc:
                self._deprecated_models.add(model_name)
                last_err = exc
                continue
            except LLMServiceUnavailableError as exc:
                last_err = exc
                continue

        if data is None:
            raise last_err or LLMRequestError("Gemini generation model unavailable.")

        try:
            candidate = data["candidates"][0]
            finish_reason = candidate.get("finishReason")
            parts = candidate["content"]["parts"]
            text = "".join(str(p.get("text", "")) for p in parts if isinstance(p, dict))
        except (KeyError, IndexError, TypeError) as exc:
            raise LLMRequestError(f"Unexpected Gemini response structure: {exc}") from exc

        if not text.strip():
            raise LLMRequestError(
                f"Gemini returned an empty response (finishReason={finish_reason or 'unknown'})."
            )
        if finish_reason == "MAX_TOKENS":
            raise LLMRequestError("Gemini response was truncated at maxOutputTokens (MAX_TOKENS).")
        return text

    def _call_openai_compatible(self, system_prompt: str, user_prompt: str) -> str:
        base = self.settings.llm_base_url.rstrip("/") or "https://api.openai.com/v1"
        url = f"{base}/chat/completions"
        headers = {
            "Authorization": f"Bearer {self.settings.llm_api_key.strip()}",
            "Content-Type": "application/json",
        }
        payload = {
            "model": self.settings.llm_model,
            "temperature": 0.1,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        }
        data = self._post_json(url, headers, payload)
        try:
            content = data["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as exc:
            raise LLMRequestError(f"Unexpected OpenAI-compatible response structure: {exc}") from exc
        if not isinstance(content, str) or not content.strip():
            raise LLMRequestError("OpenAI-compatible provider returned an empty response.")
        return content

    def generate_structured(
        self,
        system_prompt: str,
        user_prompt: str,
        response_model: type[T],
        max_retries: int = 2,
    ) -> T:
        """Call configured LLM provider, validate against response_model, and retry malformed JSON."""
        if not self.is_configured:
            raise LLMNotConfiguredError(
                "LLM_API_KEY is not configured. Add an API key in backend/.env to enable AI concept extraction."
            )

        provider = self.settings.llm_provider.strip().lower()
        schema_dict: dict | None = None
        if provider == "gemini":
            try:
                schema_dict = response_model.model_json_schema()
            except Exception:
                schema_dict = None

        attempt_prompt = user_prompt
        last_error: Exception | None = None

        for attempt in range(max_retries + 1):
            try:
                if provider == "gemini":
                    raw_text = self._call_gemini(
                        system_prompt,
                        attempt_prompt,
                        response_json_schema=schema_dict,
                    )
                elif provider in ("openai", "openai_compatible"):
                    raw_text = self._call_openai_compatible(system_prompt, attempt_prompt)
                else:
                    raise LLMRequestError(f"Unsupported LLM_PROVIDER '{self.settings.llm_provider}'.")

                cleaned = _strip_json_fences(raw_text)
                if not cleaned:
                    raise ValueError("Empty JSON response body.")
                parsed = json.loads(cleaned)
                return response_model.model_validate(parsed)
            except (json.JSONDecodeError, ValidationError, ValueError) as exc:
                last_error = exc
                err_kind = type(exc).__name__
                err_msg = self._sanitize_text(str(exc))[:240]
                logger.warning(
                    "Structured LLM validation failed on attempt %d/%d (%s for %s).",
                    attempt + 1,
                    max_retries + 1,
                    err_kind,
                    response_model.__name__,
                )
                if attempt < max_retries:
                    attempt_prompt = (
                        f"{user_prompt}\n\n"
                        f"[CORRECTIVE RETRY {attempt + 1}]: Your previous output failed {response_model.__name__} "
                        f"validation ({err_kind}: {err_msg}). Return ONLY a complete, valid JSON object matching "
                        f"the exact schema with concise entries and no truncation or markdown."
                    )
                    continue
                raise LLMRequestError(
                    f"LLM returned invalid structured JSON after {max_retries + 1} attempt(s): {err_msg}"
                ) from exc
            except LLMRequestError as exc:
                last_error = exc
                msg_lower = str(exc).lower()
                is_empty_or_trunc = "truncated" in msg_lower or "empty response" in msg_lower
                logger.warning(
                    "LLM request attempt %d/%d raised %s (%s).",
                    attempt + 1,
                    max_retries + 1,
                    type(exc).__name__,
                    self._sanitize_text(str(exc))[:160],
                )
                if is_empty_or_trunc and attempt < max_retries:
                    attempt_prompt = (
                        f"{user_prompt}\n\n"
                        f"[CORRECTIVE RETRY {attempt + 1}]: Previous response was empty or truncated. "
                        f"Return a concise, complete, valid JSON object matching {response_model.__name__}."
                    )
                    continue
                raise

        raise LLMRequestError(f"LLM structured output failed: {last_error}")

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        """Generate dense vector embeddings for document chunks or search queries."""
        if not self.is_configured:
            raise LLMNotConfiguredError("LLM_API_KEY is not configured for embeddings.")
        if not texts:
            return []

        provider = self.settings.llm_provider.strip().lower()
        if provider == "gemini":
            base = self.settings.llm_base_url.rstrip("/") or "https://generativelanguage.googleapis.com"
            candidates = [self.settings.embedding_model] + [
                m for m in GEMINI_EMBEDDING_FALLBACKS if m != self.settings.embedding_model
            ]
            last_not_found: LLMModelNotFoundError | None = None
            data: dict | None = None
            for idx, emb_model in enumerate(candidates):
                url = f"{base}/v1beta/models/{emb_model}:batchEmbedContents"
                payload = {
                    "requests": [
                        {
                            "model": f"models/{emb_model}",
                            "content": {"parts": [{"text": t[:4000]}]},
                            "outputDimensionality": self.settings.embedding_dim,
                        }
                        for t in texts
                    ]
                }
                try:
                    data = self._post_json(url, self._gemini_headers(), payload)
                    if idx > 0:
                        logger.info(
                            "Configured Gemini embedding model '%s' returned 404; succeeded with fallback '%s'.",
                            self.settings.embedding_model,
                            emb_model,
                        )
                    break
                except LLMModelNotFoundError as exc:
                    last_not_found = exc
                    continue

            if data is None:
                raise last_not_found or LLMRequestError("Gemini embedding model unavailable.")
            try:
                return [list(item["values"]) for item in data["embeddings"]]
            except (KeyError, TypeError) as exc:
                raise LLMRequestError(f"Unexpected Gemini embeddings response: {exc}") from exc

        if provider in ("openai", "openai_compatible"):
            base = self.settings.llm_base_url.rstrip("/") or "https://api.openai.com/v1"
            url = f"{base}/embeddings"
            headers = {
                "Authorization": f"Bearer {self.settings.llm_api_key.strip()}",
                "Content-Type": "application/json",
            }
            payload = {
                "model": self.settings.embedding_model,
                "input": [t[:4000] for t in texts],
            }
            data = self._post_json(url, headers, payload)
            try:
                return [list(item["embedding"]) for item in data["data"]]
            except (KeyError, TypeError) as exc:
                raise LLMRequestError(f"Unexpected OpenAI embeddings response: {exc}") from exc

        raise LLMRequestError(f"Unsupported LLM_PROVIDER '{self.settings.llm_provider}'.")
