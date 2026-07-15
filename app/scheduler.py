"""Scheduled jobs (APScheduler, in-process — fits a single Render web service;
set ENABLE_SCHEDULER=false and use Render Cron Jobs hitting the /api endpoints
if the service ever scales past one instance).

- morning:  refresh external context, send the context message (+ at most one
  nudge / pattern alert, §9b rule 6)
- evening:  refresh external context again (pressure trend)
- sunday:   weekly report + gentle knowledge-sync invitation (§12 ritual)
"""
import logging
from datetime import date

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger

from app.config import config
from app.db import session_scope
from app.messaging import send_whatsapp
from app.services.assistant import pick_nudge
from app.services.calendar_svc import fetch_today_events
from app.services.cycle import cycle_info
from app.services.reports import weekly_report
from app.services.weather import update_external_context

log = logging.getLogger(__name__)


def refresh_context() -> None:
    with session_scope() as session:
        update_external_context(session, calendar_data=fetch_today_events())


def morning_job() -> None:
    """Context message: weather, calendar, cycle — plus at most one nudge."""
    try:
        with session_scope() as session:
            row = update_external_context(session, calendar_data=fetch_today_events())
            parts = ["Guten Morgen Derya ☀️"]

            if row and row.weather:
                w = row.weather
                line = f"{config.CITY} {w.get('temp')}°C, {w.get('condition', '')}"
                if row.pressure_change is not None and row.pressure_change <= -3:
                    line += ", Luftdruck fällt"
                parts.append(line + ".")
            if row and row.calendar:
                count = row.calendar.get("event_count", 0)
                if count:
                    first_time = (row.calendar.get("times") or [None])[0]
                    parts.append(
                        f"Du hast heute {count} Termin{'e' if count != 1 else ''}"
                        + (f", der erste um {first_time}" if first_time and first_time != "ganztägig" else "") + "."
                    )
                else:
                    parts.append("Dein Kalender ist heute frei.")
            info = cycle_info(session, date.today())
            if info:
                parts.append(f"Zyklustag {info['cycle_day']} ({info['phase']}).")
            parts.append("Wie hast du geschlafen, und hast du Elvanse schon genommen?")

            nudge = pick_nudge(session)

        send_whatsapp(" ".join(parts))
        if nudge:
            send_whatsapp(nudge)
    except Exception:
        log.exception("morning job failed")


def sunday_job() -> None:
    try:
        with session_scope() as session:
            report = weekly_report(session)
        send_whatsapp(report)
        send_whatsapp(
            "Magst du mir bei Gelegenheit was Neues aus deinen ChatGPT/Claude-Gesprächen "
            "geben? Einfach dein aktuelles Memory hier reinkopieren — nur wenn du magst."
        )
    except Exception:
        log.exception("sunday job failed")


def start_scheduler() -> BackgroundScheduler | None:
    if not config.ENABLE_SCHEDULER:
        log.info("scheduler disabled via ENABLE_SCHEDULER")
        return None
    scheduler = BackgroundScheduler(timezone=config.TIMEZONE)
    scheduler.add_job(morning_job, CronTrigger(hour=config.MORNING_MESSAGE_HOUR, minute=0))
    scheduler.add_job(refresh_context, CronTrigger(hour=18, minute=0))
    scheduler.add_job(
        sunday_job,
        CronTrigger(day_of_week=config.WEEKLY_REPORT_DAY, hour=config.WEEKLY_REPORT_HOUR, minute=0),
    )
    scheduler.start()
    log.info("scheduler started (morning %d:00, report %s %d:00)",
             config.MORNING_MESSAGE_HOUR, config.WEEKLY_REPORT_DAY, config.WEEKLY_REPORT_HOUR)
    return scheduler
