"""Outbound WhatsApp messages via Twilio.

WhatsApp caps message bodies at 1600 chars — longer texts (e.g. the weekly
report) are split at paragraph boundaries.
"""
import logging

from twilio.rest import Client

from app.config import config

log = logging.getLogger(__name__)

MAX_LEN = 1500  # a little headroom below Twilio's 1600 limit


def _client() -> Client:
    return Client(config.TWILIO_ACCOUNT_SID, config.TWILIO_AUTH_TOKEN)


def _split(text: str) -> list[str]:
    if len(text) <= MAX_LEN:
        return [text]
    chunks, current = [], ""
    for para in text.split("\n\n"):
        candidate = f"{current}\n\n{para}" if current else para
        if len(candidate) > MAX_LEN and current:
            chunks.append(current)
            current = para
        else:
            current = candidate
    if current:
        chunks.append(current)
    return chunks


def send_whatsapp(body: str, to: str | None = None) -> None:
    """Send a WhatsApp message to Derya (default) — used by scheduler + async replies."""
    to = to or config.MY_WHATSAPP_NUMBER
    client = _client()
    for chunk in _split(body):
        client.messages.create(
            from_=config.TWILIO_WHATSAPP_NUMBER,
            to=to,
            body=chunk,
        )
    log.info("Sent WhatsApp message (%d chars) to %s", len(body), to)
