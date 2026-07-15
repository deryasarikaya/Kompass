"""Speech-to-text via the OpenAI Whisper API."""
import os
import tempfile
import uuid

from openai import OpenAI

from app.config import config


def transcribe(audio_path: str) -> str:
    """Transcribe an audio file (mp3/wav/m4a — anything Whisper accepts)."""
    client = OpenAI(api_key=config.OPENAI_API_KEY)
    with open(audio_path, "rb") as f:
        result = client.audio.transcriptions.create(
            model="whisper-1",
            file=f,
            language="de",  # Derya speaks German; pinning improves accuracy
        )
    return result.text.strip()


def transcribe_bytes(data: bytes, suffix: str = ".wav") -> str:
    """Transcribe in-memory audio (browser recordings arrive as WAV — Whisper
    takes that directly, no ffmpeg needed)."""
    path = os.path.join(tempfile.gettempdir(), f"kompass_web_{uuid.uuid4().hex}{suffix}")
    try:
        with open(path, "wb") as f:
            f.write(data)
        return transcribe(path)
    finally:
        try:
            os.remove(path)
        except OSError:
            pass
