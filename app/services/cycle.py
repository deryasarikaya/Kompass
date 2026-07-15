"""Cycle day & phase calculation.

The cycle start date lives in settings (updatable via WhatsApp when a new period
starts: "Zyklusstart heute") with the CYCLE_START_DATE env var as bootstrap value.

Phase boundaries (standard textbook split, scaled to the configured cycle length):
    menstrual   day 1-5
    follicular  day 6 .. ovulation-2
    ovulatory   ovulation-1 .. ovulation+1   (ovulation ≈ length - 14)
    luteal      ovulation+2 .. end
This is deliberately simple — a mirror, not a medical model.
"""
from datetime import date, timedelta

from app.config import config
from app.models import get_setting


def cycle_info(session, on_date: date | None = None) -> dict | None:
    """Return {'cycle_day': int, 'phase': str} for a date, or None if no start date set."""
    on_date = on_date or date.today()
    start_str = get_setting(session, "cycle_start_date", config.CYCLE_START_DATE or None)
    if not start_str:
        return None
    start = date.fromisoformat(start_str)
    length = int(get_setting(session, "cycle_length_days", str(config.CYCLE_LENGTH_DAYS)))

    if on_date < start:
        # date before the recorded start: project backwards using cycle length
        days_back = (start - on_date).days
        day = length - ((days_back - 1) % length)
    else:
        day = ((on_date - start).days % length) + 1
    return {"cycle_day": day, "phase": phase_for_day(day, length)}


def phase_for_day(day: int, length: int = 28) -> str:
    ovulation = max(length - 14, 8)  # luteal phase is ~14 days regardless of length
    if day <= 5:
        return "menstrual"
    if day < ovulation - 1:
        return "follicular"
    if day <= ovulation + 1:
        return "ovulatory"
    return "luteal"


def set_cycle_start(session, start: date) -> None:
    from app.models import set_setting
    set_setting(session, "cycle_start_date", start.isoformat())


def estimated_next_luteal_start(session, from_date: date | None = None) -> date | None:
    """First day of the next luteal phase — used by the proactive planner (§9b)."""
    from_date = from_date or date.today()
    info = cycle_info(session, from_date)
    if not info:
        return None
    length = int(get_setting(session, "cycle_length_days", str(config.CYCLE_LENGTH_DAYS)))
    ovulation = max(length - 14, 8)
    luteal_day = ovulation + 2
    delta = (luteal_day - info["cycle_day"]) % length
    return from_date + timedelta(days=delta)
