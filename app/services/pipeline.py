"""Shared message-processing pipeline.

WhatsApp (webhook) and the web app ("Therapeutenzimmer") are two surfaces over
the exact same brain: transcript in → context → extraction → check-in reply or
conversation. This module holds that core so both stay in sync.
"""
import logging
from datetime import date

from app.db import session_scope
from app.models import Checkin
from app.services.context import load_context, local_now
from app.services.conversation import converse
from app.services.extraction import extract, persist
from app.services.reply import generate_reply

log = logging.getLogger(__name__)


def checkin_type_for_now() -> str:
    hour = local_now().hour
    if hour < 11:
        return "morning"
    if hour >= 17:
        return "evening"
    return "spontaneous"


def process_transcript(transcript: str, duration: float | None = None) -> str:
    """Full pipeline for one incoming message (voice transcript or text).
    Persists everything and returns the reply text. Raises on failure —
    each surface decides how to degrade (WhatsApp apology vs. web error box)."""
    with session_scope() as session:
        today = date.today()
        ctx = load_context(session, today)

        checkin = Checkin(
            raw_transcript=transcript,
            audio_duration_sec=duration,
            type=checkin_type_for_now(),
        )
        session.add(checkin)
        session.flush()

        extracted = extract(session, transcript, ctx)

        if extracted.get("mode") == "conversation":
            checkin.type = "conversation"
            persist(session, extracted, checkin, today)  # keep hard data mentioned in passing
            return converse(session, transcript, ctx)

        saved = persist(session, extracted, checkin, today)
        return generate_reply(session, transcript, extracted, saved, ctx)
