"""Central configuration, loaded once from environment / .env.

Every secret and personal setting lives in the environment (design principle §3.6:
nothing hardcoded). Missing optional integrations degrade gracefully instead of
crashing the app — Kompass should keep logging even if e.g. the weather API is down.
"""
import os
from dotenv import load_dotenv

load_dotenv()


class Config:
    # Twilio / WhatsApp
    TWILIO_ACCOUNT_SID = os.getenv("TWILIO_ACCOUNT_SID", "")
    TWILIO_AUTH_TOKEN = os.getenv("TWILIO_AUTH_TOKEN", "")
    TWILIO_WHATSAPP_NUMBER = os.getenv("TWILIO_WHATSAPP_NUMBER", "")
    MY_WHATSAPP_NUMBER = os.getenv("MY_WHATSAPP_NUMBER", "")

    # OpenAI (Whisper + chat model)
    OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "")
    LLM_MODEL = os.getenv("LLM_MODEL", "gpt-4o-mini")

    # Context providers
    OPENWEATHER_API_KEY = os.getenv("OPENWEATHER_API_KEY", "")
    GOOGLE_CALENDAR_CREDENTIALS = os.getenv("GOOGLE_CALENDAR_CREDENTIALS", "")
    GOOGLE_CALENDAR_ID = os.getenv("GOOGLE_CALENDAR_ID", "primary")

    # Database: PostgreSQL in production, SQLite fallback for local tinkering
    DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///kompass.db")

    # Personal configuration
    CYCLE_START_DATE = os.getenv("CYCLE_START_DATE", "")  # ISO date
    CYCLE_LENGTH_DAYS = int(os.getenv("CYCLE_LENGTH_DAYS", "28"))
    CITY = os.getenv("CITY", "Stuttgart")
    TIMEZONE = os.getenv("TIMEZONE", "Europe/Berlin")

    # Scheduler
    MORNING_MESSAGE_HOUR = int(os.getenv("MORNING_MESSAGE_HOUR", "7"))
    WEEKLY_REPORT_DAY = os.getenv("WEEKLY_REPORT_DAY", "sun")
    WEEKLY_REPORT_HOUR = int(os.getenv("WEEKLY_REPORT_HOUR", "19"))
    ENABLE_SCHEDULER = os.getenv("ENABLE_SCHEDULER", "true").lower() == "true"

    # Medication safety rail (§7): the doctor-approved self-dosing range.
    # Logged values outside this range are stored but flagged, never mirrored back.
    ELVANSE_MIN_DAILY_MG = 20
    ELVANSE_MAX_DAILY_MG = 80


config = Config()
