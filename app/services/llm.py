"""Thin wrapper around the chat LLM (default: gpt-4o-mini — cheap enough for
daily use, and the OpenAI key is already required for Whisper, so one key runs
everything). Model is swappable via LLM_MODEL.
"""
import json
import logging

from openai import OpenAI

from app.config import config

log = logging.getLogger(__name__)

_client: OpenAI | None = None


def _get_client() -> OpenAI:
    global _client
    if _client is None:
        _client = OpenAI(api_key=config.OPENAI_API_KEY)
    return _client


def chat(system: str, user: str, json_mode: bool = False, temperature: float = 0.4) -> str:
    """Single-turn completion. Raises on API errors — callers decide how to degrade."""
    kwargs = {"response_format": {"type": "json_object"}} if json_mode else {}
    response = _get_client().chat.completions.create(
        model=config.LLM_MODEL,
        temperature=temperature,
        messages=[
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
        **kwargs,
    )
    return response.choices[0].message.content or ""


def chat_json(system: str, user: str) -> dict:
    """Completion that must return a JSON object; returns {} on parse failure."""
    raw = chat(system, user, json_mode=True, temperature=0.1)
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        log.error("LLM returned invalid JSON: %s", raw[:500])
        return {}
