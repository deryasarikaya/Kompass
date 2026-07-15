"""Twilio WhatsApp webhook — the single entry point for everything Derya sends.

Routing:
- Voice note  → download → ffmpeg → Whisper → extraction → check-in or conversation
- Text command ("stil ...", "report", "wo stehe ich", "spiegel", "zyklusstart", "hilfe")
  → handled instantly, replied via TwiML
- Long pasted text (ChatGPT/Claude memory) → knowledge import
- Other text → same pipeline as voice (text check-in / conversation)

Heavy work (Whisper + LLM, easily 10-30s) runs in a background thread; the
webhook acks immediately so Twilio's 15s timeout never bites. The final answer
goes out via the Twilio REST API.
"""
import logging
import threading
from datetime import date

from flask import Blueprint, request
from twilio.twiml.messaging_response import MessagingResponse

from app.db import session_scope
from app.messaging import send_whatsapp
from app.services import audio as audio_svc
from app.services.assistant import status_overview
from app.services.cycle import set_cycle_start
from app.services.knowledge_sync import import_text
from app.services.persona import set_persona
from app.services.pipeline import process_transcript
from app.services.reports import weekly_report
from app.services.similar_days import mirror_message
from app.services.transcription import transcribe

log = logging.getLogger(__name__)
webhook_bp = Blueprint("webhook", __name__)

HELP_TEXT = (
    "Ich verstehe:\n"
    "🎤 Sprachnachricht → Check-in oder freies Gespräch\n"
    "• *report* – Wochenreport jetzt\n"
    "• *wo stehe ich* – Standort der letzten 7 Tage\n"
    "• *spiegel* – ähnliche Tage aus deiner Elvanse-Historie\n"
    "• *stil <direkt|warm|coach|nuechtern>* – Persona wechseln\n"
    "• *stil custom <Text>* – eigener Charakter\n"
    "• *zyklusstart* – heute als Tag 1 setzen\n"
    "• *gewohnheit neu <Name>* / *gewohnheit weg <Name>* / *gewohnheiten*\n"
    "• Langen Text einfügen → Wissens-Import (ChatGPT/Claude-Memory)"
)

KNOWLEDGE_PASTE_MIN_CHARS = 600  # longer pasted texts are treated as memory imports


def _handle_command(body: str) -> str | None:
    """Instant text commands. Returns reply text, or None if not a command."""
    text = body.strip().lower()

    if text in ("hilfe", "help", "?"):
        return HELP_TEXT

    if text.startswith("stil") or text.startswith("persona"):
        rest = body.strip().split(maxsplit=1)[1] if len(body.split()) > 1 else ""
        with session_scope() as session:
            if rest.lower().startswith("custom"):
                custom = rest[6:].strip()
                return set_persona(session, custom_prompt=custom or None)
            return set_persona(session, preset=rest.lower().strip() or None)

    if text.startswith("zyklusstart"):
        with session_scope() as session:
            set_cycle_start(session, date.today())
        return "Notiert — heute ist Zyklustag 1. Gute Besserung, falls es zwickt. 💛"

    if text in ("wo stehe ich", "standort", "status"):
        with session_scope() as session:
            return status_overview(session)

    if text in ("spiegel", "ähnliche tage", "aehnliche tage"):
        with session_scope() as session:
            return mirror_message(session)

    if text in ("report", "wochenreport"):
        with session_scope() as session:
            return weekly_report(session)

    if text.startswith("gewohnheit") :
        from app.services.habits import add_habit, list_habits, remove_habit
        parts = body.strip().split(maxsplit=2)
        sub = parts[1].lower() if len(parts) > 1 else ""
        rest = parts[2] if len(parts) > 2 else ""
        with session_scope() as session:
            if sub in ("neu", "add"):
                return add_habit(session, rest)
            if sub in ("weg", "stopp", "stop", "löschen"):
                return remove_habit(session, rest)
            return list_habits(session)

    if text in ("gewohnheiten", "habits"):
        from app.services.habits import list_habits
        with session_scope() as session:
            return list_habits(session)

    return None


def _process_message(transcript: str, duration: float | None) -> None:
    """Run the shared pipeline and deliver the reply via WhatsApp."""
    try:
        reply = process_transcript(transcript, duration)
        send_whatsapp(reply)
    except Exception:
        log.exception("message processing failed")
        send_whatsapp(
            "Da ist gerade etwas schiefgelaufen bei der Verarbeitung — deine Nachricht "
            "ist aber angekommen und gespeichert. Ich schaue es mir an."
        )


def _process_voice(media_url: str) -> None:
    ogg = mp3 = None
    try:
        ogg = audio_svc.download_media(media_url)
        mp3 = audio_svc.ogg_to_mp3(ogg)
        duration = audio_svc.audio_duration_sec(mp3)
        transcript = transcribe(mp3)
        if not transcript:
            send_whatsapp("Ich konnte in der Sprachnachricht leider nichts verstehen — magst du es nochmal versuchen?")
            return
        _process_message(transcript, duration)
    except Exception:
        log.exception("voice processing failed")
        send_whatsapp("Beim Verarbeiten deiner Sprachnachricht ist etwas schiefgelaufen. Versuch's gern nochmal.")
    finally:
        audio_svc.cleanup(*(p for p in (ogg, mp3) if p))


@webhook_bp.route("/webhook/twilio", methods=["POST"])
def twilio_webhook():
    response = MessagingResponse()
    num_media = int(request.form.get("NumMedia", 0))
    body = request.form.get("Body", "").strip()

    if num_media > 0 and "audio" in (request.form.get("MediaContentType0") or ""):
        media_url = request.form.get("MediaUrl0")
        threading.Thread(target=_process_voice, args=(media_url,), daemon=True).start()
        response.message("🎧 Angekommen — ich höre rein und melde mich gleich.")
        return str(response), 200, {"Content-Type": "application/xml"}

    if body:
        command_reply = _handle_command(body)
        if command_reply is not None:
            response.message(command_reply)
            return str(response), 200, {"Content-Type": "application/xml"}

        if len(body) >= KNOWLEDGE_PASTE_MIN_CHARS:
            def _import():
                with session_scope() as session:
                    result = import_text(session, body, source="chatgpt")
                send_whatsapp(
                    f"Wissens-Import fertig: {result['added']} neue Einträge übernommen, "
                    f"{result['skipped']} kannte ich schon."
                )
            threading.Thread(target=_import, daemon=True).start()
            response.message("📥 Danke — ich lese das durch und übernehme, was neu ist.")
            return str(response), 200, {"Content-Type": "application/xml"}

        # normal text message → same pipeline as voice
        threading.Thread(target=_process_message, args=(body, None), daemon=True).start()
        return str(response), 200, {"Content-Type": "application/xml"}

    response.message("Ich habe nichts empfangen, was ich verarbeiten kann. Schreib *hilfe* für die Befehle.")
    return str(response), 200, {"Content-Type": "application/xml"}
