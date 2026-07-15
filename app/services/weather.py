"""OpenWeatherMap integration (Stuttgart): temperature, condition, pressure —
and the pressure change vs. yesterday, which matters for migraine/flare
correlation (§6 external_context).
"""
import logging
from datetime import date, timedelta

import requests

from app.config import config
from app.models import ExternalContext

log = logging.getLogger(__name__)

OWM_URL = "https://api.openweathermap.org/data/2.5/weather"


def fetch_weather() -> dict | None:
    if not config.OPENWEATHER_API_KEY:
        return None
    try:
        response = requests.get(OWM_URL, params={
            "q": config.CITY, "appid": config.OPENWEATHER_API_KEY,
            "units": "metric", "lang": "de",
        }, timeout=15)
        response.raise_for_status()
        data = response.json()
        return {
            "temp": round(data["main"]["temp"], 1),
            "feels_like": round(data["main"]["feels_like"], 1),
            "pressure": data["main"]["pressure"],
            "humidity": data["main"]["humidity"],
            "condition": data["weather"][0]["description"] if data.get("weather") else None,
        }
    except Exception:
        log.exception("weather fetch failed — continuing without")
        return None


def update_external_context(session, calendar_data: dict | None = None) -> ExternalContext | None:
    """Upsert today's external_context row with weather (+ pressure delta) and calendar."""
    today = date.today()
    weather = fetch_weather()

    row = session.query(ExternalContext).filter_by(date=today).first()
    if row is None:
        row = ExternalContext(date=today)
        session.add(row)

    if weather:
        row.weather = weather
        yesterday = session.query(ExternalContext).filter_by(date=today - timedelta(days=1)).first()
        if yesterday and yesterday.weather and yesterday.weather.get("pressure"):
            row.pressure_change = float(weather["pressure"] - yesterday.weather["pressure"])
    if calendar_data is not None:
        row.calendar = calendar_data
    return row
