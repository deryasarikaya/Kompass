"""Check-in & Gespräch — reinsprechen wie bei WhatsApp, nur im Browser.

Uses the exact same pipeline as the WhatsApp webhook: Whisper transcription,
extraction into the domain tables, check-in reply or conversation mode.
"""
import hashlib

import streamlit as st

from app.services.pipeline import process_transcript
from app.services.transcription import transcribe_bytes

st.title("🎙️ Dein Raum")
st.caption(
    "Sprich frei — Tages-Check-in oder einfach laut denken. Kompass erkennt selbst, "
    "was es ist, und speichert, was zählt. Alles landet in derselben Datenbank wie "
    "deine WhatsApp-Nachrichten."
)

if "chat" not in st.session_state:
    st.session_state.chat = []
if "last_audio_hash" not in st.session_state:
    st.session_state.last_audio_hash = None

for role, message in st.session_state.chat:
    with st.chat_message(role, avatar="🧡" if role == "user" else "🧭"):
        st.write(message)


def _respond(transcript: str, duration: float | None = None) -> None:
    st.session_state.chat.append(("user", transcript))
    with st.chat_message("user", avatar="🧡"):
        st.write(transcript)
    with st.chat_message("assistant", avatar="🧭"):
        with st.spinner("Kompass denkt nach..."):
            try:
                reply = process_transcript(transcript, duration)
            except Exception:
                reply = ("Da ist etwas schiefgelaufen bei der Verarbeitung — deine Nachricht "
                         "ist gespeichert, aber ich konnte gerade nicht antworten. "
                         "Versuch es gleich nochmal.")
        st.write(reply)
    st.session_state.chat.append(("assistant", reply))
    # clear caches so the charts on the other pages show the new data immediately
    st.cache_data.clear()


audio = st.audio_input("Sprachnachricht aufnehmen")
if audio is not None:
    data = audio.getvalue()
    audio_hash = hashlib.sha256(data).hexdigest()
    if audio_hash != st.session_state.last_audio_hash:  # only process a NEW recording
        st.session_state.last_audio_hash = audio_hash
        with st.spinner("Ich höre zu..."):
            try:
                transcript = transcribe_bytes(data, suffix=".wav")
            except Exception:
                transcript = ""
                st.error("Die Aufnahme konnte nicht transkribiert werden — bitte nochmal versuchen.")
        if transcript:
            _respond(transcript, duration=round(len(data) / 32000, 1))  # ≈ sec bei 16kHz/16bit

text = st.chat_input("...oder schreib mir")
if text:
    _respond(text.strip())

st.divider()
st.caption(
    "💡 Kompass ist ein Spiegel und Denkpartner, kein Ersatz für Therapie oder für "
    "echte Menschen in deinem Leben."
)
