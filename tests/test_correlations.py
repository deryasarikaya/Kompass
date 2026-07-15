"""Correlation engine (§9): detects real patterns, stays silent on thin data."""
from datetime import date, timedelta

from app.models import Body, ExternalContext, Mood, Relationship, Sleep
from app.services.correlations import (
    check_movement_energy, check_sleep_mood_next_day, pattern_alert,
    run_analysis, todays_risk_factors,
)
from app.services.cycle import set_cycle_start

TODAY = date.today()


def _day(offset: int) -> date:
    return TODAY - timedelta(days=offset)


def test_movement_energy_correlation_detected(session):
    for i in range(1, 11):
        moved = i % 2 == 0
        session.add(Mood(date=_day(i), mood_score=6, energy_score=8 if moved else 4))
        if moved:
            session.add(Body(date=_day(i), physical_activity=[{"type": "Spaziergang"}]))
    session.flush()

    finding = check_movement_energy(session, _day(42))
    assert finding is not None
    assert "Energie" in finding["content"]
    assert "Bewegung" in finding["content"]


def test_movement_check_silent_on_thin_data(session):
    """Honesty rule: below the minimum group size, no pattern is claimed."""
    session.add(Mood(date=_day(1), energy_score=9, mood_score=7))
    session.add(Body(date=_day(1), physical_activity=[{"type": "Yoga"}]))
    session.add(Mood(date=_day(2), energy_score=3, mood_score=5))
    session.flush()
    assert check_movement_energy(session, _day(42)) is None


def test_short_sleep_next_day_mood(session):
    # 14 baseline days around mood 7, plus short-sleep nights followed by mood 4
    for i in range(5, 19):
        session.add(Mood(date=_day(i), mood_score=7, energy_score=6))
    for i in (2, 3, 4):
        session.add(Sleep(date=_day(i + 1), hours=5.0, quality=4))
        session.add(Mood(date=_day(i), mood_score=4, energy_score=4))
    session.flush()

    finding = check_sleep_mood_next_day(session, _day(42))
    assert finding is not None
    assert "6h" in finding["content"]


def test_pattern_alert_fires_on_triple_combination(session):
    set_cycle_start(session, TODAY - timedelta(days=23))  # luteal today
    session.add(Sleep(date=TODAY, hours=5.0, quality=4))
    session.add(ExternalContext(date=TODAY, calendar={"event_count": 5}, pressure_change=-1.0))
    session.flush()

    factors = todays_risk_factors(session)
    assert len(factors) >= 3
    alert = pattern_alert(session)
    assert alert is not None
    # tone rules: gentle suggestion, no fear language
    assert "Raum" in alert
    for bad in ("musst", "Warnung", "gefährlich", "schlimm"):
        assert bad not in alert


def test_pattern_alert_silent_below_three_factors(session):
    set_cycle_start(session, TODAY - timedelta(days=23))
    session.flush()
    assert pattern_alert(session) is None


def test_run_analysis_deduplicates_insights(session):
    for i in range(1, 11):
        moved = i % 2 == 0
        session.add(Mood(date=_day(i), mood_score=6, energy_score=8 if moved else 4))
        if moved:
            session.add(Body(date=_day(i), physical_activity=[{"type": "Rad"}]))
    session.flush()

    first = run_analysis(session, persist=True)
    session.flush()
    run_analysis(session, persist=True)
    session.flush()

    from app.models import Insight
    assert len(first) >= 1
    # second run must not create duplicate rows
    contents = [i.content for i in session.query(Insight).all()]
    assert len(contents) == len(set(contents))
