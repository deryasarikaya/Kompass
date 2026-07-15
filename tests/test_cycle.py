"""Cycle day & phase calculation (§ Zyklus-Modul)."""
from datetime import date

from app.models import set_setting
from app.services.cycle import (
    cycle_info, estimated_next_luteal_start, phase_for_day, set_cycle_start,
)


def test_phase_boundaries_28_days():
    assert phase_for_day(1) == "menstrual"
    assert phase_for_day(5) == "menstrual"
    assert phase_for_day(6) == "follicular"
    assert phase_for_day(12) == "follicular"
    assert phase_for_day(13) == "ovulatory"   # ovulation day 14 ± 1
    assert phase_for_day(15) == "ovulatory"
    assert phase_for_day(16) == "luteal"
    assert phase_for_day(28) == "luteal"


def test_cycle_info_counts_from_start(session):
    set_cycle_start(session, date(2026, 7, 1))
    info = cycle_info(session, date(2026, 7, 1))
    assert info == {"cycle_day": 1, "phase": "menstrual"}
    info = cycle_info(session, date(2026, 7, 24))
    assert info["cycle_day"] == 24
    assert info["phase"] == "luteal"


def test_cycle_wraps_after_length(session):
    set_cycle_start(session, date(2026, 6, 1))
    # 2026-06-29 is day 1 of the next 28-day cycle
    assert cycle_info(session, date(2026, 6, 29))["cycle_day"] == 1


def test_no_start_date_returns_none(session):
    assert cycle_info(session, date(2026, 7, 1)) is None


def test_custom_cycle_length(session):
    set_cycle_start(session, date(2026, 7, 1))
    set_setting(session, "cycle_length_days", "30")
    # ovulation ≈ day 16 for a 30-day cycle → day 18 is luteal
    assert cycle_info(session, date(2026, 7, 18))["phase"] == "luteal"


def test_next_luteal_start_is_in_future(session):
    set_cycle_start(session, date(2026, 7, 1))
    start = estimated_next_luteal_start(session, date(2026, 7, 2))  # day 2
    assert start is not None
    info = cycle_info(session, start)
    assert info["phase"] == "luteal"
    assert start >= date(2026, 7, 2)
