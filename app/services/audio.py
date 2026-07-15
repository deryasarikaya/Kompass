"""Audio handling: download Twilio voice notes (.ogg) and convert to mp3.

Twilio delivers WhatsApp voice messages as OGG/Opus, which the Whisper API does
not accept — hence the ffmpeg hop (§5 of the brief).
"""
import os
import subprocess
import tempfile
import uuid

import requests

from app.config import config


class AudioError(RuntimeError):
    pass


def download_media(media_url: str) -> str:
    """Download a Twilio media file (requires Basic Auth) to a temp .ogg path."""
    response = requests.get(
        media_url,
        auth=(config.TWILIO_ACCOUNT_SID, config.TWILIO_AUTH_TOKEN),
        timeout=30,
    )
    response.raise_for_status()
    path = os.path.join(tempfile.gettempdir(), f"kompass_{uuid.uuid4().hex}.ogg")
    with open(path, "wb") as f:
        f.write(response.content)
    return path


def ogg_to_mp3(ogg_path: str) -> str:
    """Convert ogg → mp3 via ffmpeg. Raises AudioError with a clear message if
    ffmpeg is missing (common local-setup issue, documented in README)."""
    mp3_path = ogg_path.rsplit(".", 1)[0] + ".mp3"
    try:
        result = subprocess.run(
            ["ffmpeg", "-y", "-i", ogg_path, "-acodec", "libmp3lame", "-q:a", "4", mp3_path],
            capture_output=True, timeout=120,
        )
    except FileNotFoundError:
        raise AudioError("ffmpeg not found — install it and make sure it is on PATH.")
    if result.returncode != 0:
        raise AudioError(f"ffmpeg failed: {result.stderr.decode(errors='replace')[-400:]}")
    return mp3_path


def audio_duration_sec(path: str) -> float | None:
    """Duration via ffprobe; purely informational, so failures return None."""
    try:
        result = subprocess.run(
            ["ffprobe", "-v", "quiet", "-show_entries", "format=duration",
             "-of", "csv=p=0", path],
            capture_output=True, timeout=30,
        )
        return round(float(result.stdout.decode().strip()), 1)
    except Exception:
        return None


def cleanup(*paths: str) -> None:
    for p in paths:
        try:
            os.remove(p)
        except OSError:
            pass
