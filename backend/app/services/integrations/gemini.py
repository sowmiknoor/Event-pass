"""Gemini API - optional natural-language assistant / explanations.
Scheduling, capacity validation and routing stay deterministic in the backend;
Gemini only explains results. Returns None when no key is configured."""
import logging
import time

import httpx

from app.core.config import settings

log = logging.getLogger("eventpass.gemini")
RETRY_STATUSES = {429, 500, 502, 503, 504}     # temporary: rate limit / overload
RETRY_DELAYS = (1.0, 2.5)                       # seconds before attempt 2 and 3


def is_configured() -> bool:
    return bool(settings.gemini_api_key)


def generate_text(prompt: str, system: str | None = None, *, json_mode: bool = False,
                  max_tokens: int = 400, temperature: float = 0.7) -> str | None:
    """Returns the model's text, or None when no key is configured.
    Raises httpx.HTTPError on network/API errors - callers decide the fallback."""
    if not settings.gemini_api_key:
        return None
    body: dict = {"contents": [{"role": "user", "parts": [{"text": prompt}]}],
                  "generationConfig": {"maxOutputTokens": max_tokens, "temperature": temperature}}
    if json_mode:
        body["generationConfig"]["responseMimeType"] = "application/json"
    if system:
        body["systemInstruction"] = {"parts": [{"text": system}]}
    url = f"{settings.gemini_base_url.rstrip('/')}/models/{settings.gemini_model}:generateContent"
    headers = {"x-goog-api-key": settings.gemini_api_key}
    for attempt in range(len(RETRY_DELAYS) + 1):
        resp = httpx.post(url, headers=headers, json=body, timeout=15)
        if resp.status_code not in RETRY_STATUSES or attempt == len(RETRY_DELAYS):
            break
        log.info("Gemini returned %s, retrying in %ss", resp.status_code, RETRY_DELAYS[attempt])
        time.sleep(RETRY_DELAYS[attempt])
    resp.raise_for_status()
    candidates = resp.json().get("candidates") or []
    if not candidates:
        return None
    parts = candidates[0].get("content", {}).get("parts", [])
    return "".join(p.get("text", "") for p in parts) or None
