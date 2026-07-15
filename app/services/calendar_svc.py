"""Google Calendar integration (read-only): today's events as context.

Uses a service-account JSON (share your calendar with the service-account email).
If no credentials are configured, calendar context is simply skipped — the app
must never fail because an optional integration is missing.
"""
import logging
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

from app.config import config

log = logging.getLogger(__name__)


def fetch_today_events() -> dict | None:
    """Merge today's events across all configured calendars (comma-separated
    GOOGLE_CALENDAR_ID, e.g. "primary,masterschool_xyz@group.calendar.google.com").
    A calendar the service account can't access is skipped, not fatal — so one
    missing share doesn't take down the whole morning message."""
    if not config.GOOGLE_CALENDAR_CREDENTIALS:
        return None
    calendar_ids = [c.strip() for c in config.GOOGLE_CALENDAR_ID.split(",") if c.strip()]
    try:
        from google.oauth2 import service_account
        from googleapiclient.discovery import build

        creds = service_account.Credentials.from_service_account_file(
            config.GOOGLE_CALENDAR_CREDENTIALS,
            scopes=["https://www.googleapis.com/auth/calendar.readonly"],
        )
        service = build("calendar", "v3", credentials=creds, cache_discovery=False)

        tz = ZoneInfo(config.TIMEZONE)
        start = datetime.combine(datetime.now(tz).date(), time.min, tz)
        end = start + timedelta(days=1)

        all_events = []
        for cal_id in calendar_ids:
            try:
                items = service.events().list(
                    calendarId=cal_id,
                    timeMin=start.isoformat(), timeMax=end.isoformat(),
                    singleEvents=True, orderBy="startTime", maxResults=20,
                ).execute().get("items", [])
                all_events.extend(items)
            except Exception:
                log.warning("calendar '%s' unreachable (not shared with service account?) — skipping", cal_id)

        all_events.sort(key=lambda e: e.get("start", {}).get("dateTime", e.get("start", {}).get("date", "")))

        titles, times_ = [], []
        for e in all_events:
            titles.append(e.get("summary", "(ohne Titel)"))
            start_str = e.get("start", {}).get("dateTime", e.get("start", {}).get("date", ""))
            times_.append(start_str[11:16] if len(start_str) > 10 else "ganztägig")
        return {"event_count": len(all_events), "titles": titles, "times": times_}
    except Exception:
        log.exception("calendar fetch failed — continuing without")
        return None


def event_count_for(session, on_date) -> int:
    """Calendar load of a stored day (used by the similar-day search)."""
    from app.models import ExternalContext
    row = session.query(ExternalContext).filter_by(date=on_date).first()
    if row and row.calendar:
        return int(row.calendar.get("event_count", 0))
    return 0
