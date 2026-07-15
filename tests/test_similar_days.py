"""Elvanse historical mirror (§7): similarity ranking + the hard guardrails —
retrospective wording only, no recommendation language, ranked by similarity
(never by outcome), out-of-range days excluded.
"""
from datetime import date, timedelta

from app.models import Medication, Mood, Sleep
from app.services.cycle import set_cycle_start
from app.services.similar_days import (
    find_similar_days, format_mirror, mirror_message, similarity,
)

TODAY = date.today()

FORBIDDEN_PHRASES = [
    "nimm ", "probier", "empfehle", "empfehlung", "am besten wäre",
    "solltest du", "ich rate", "optimal",
]


def _seed_day(session, day, doses, phase_offset_ok=True, energy=None, sleep_h=7.0):
    for i, (mg, at) in enumerate(doses, start=1):
        session.add(Medication(date=day, dose_mg=mg, taken_at=at, intake_order=i))
    session.add(Sleep(date=day, hours=sleep_h, quality=6))
    if energy is not None:
        session.add(Mood(date=day, mood_score=energy, energy_score=energy))


def test_similarity_same_phase_beats_other_phase():
    today = {"phase": "luteal", "events": 3, "sleep_hours": 6.0, "pressure": 1010}
    same = {"phase": "luteal", "events": 3, "sleep_hours": 6.0, "pressure": 1010}
    other = {"phase": "follicular", "events": 3, "sleep_hours": 6.0, "pressure": 1010}
    assert similarity(today, same) > similarity(today, other)
    assert similarity(today, same) == 1.0


def test_ranked_by_similarity_not_outcome(session):
    """A very similar day with a BAD outcome must outrank a dissimilar 'great' day."""
    set_cycle_start(session, TODAY - timedelta(days=23))  # today ≈ day 24, luteal
    session.add(Sleep(date=TODAY, hours=6.0, quality=5))

    similar_bad = TODAY - timedelta(days=28)      # same cycle day → same phase, bad outcome
    dissimilar_good = TODAY - timedelta(days=18)  # different phase, great outcome
    _seed_day(session, similar_bad, [(20, "08:00"), (20, "14:00")], energy=3, sleep_h=6.0)
    _seed_day(session, dissimilar_good, [(30, "08:00")], energy=9, sleep_h=9.5)
    session.flush()

    result = find_similar_days(session)
    assert result[0]["date"] == similar_bad


def test_days_outside_doctor_range_excluded(session):
    set_cycle_start(session, TODAY - timedelta(days=10))
    over = TODAY - timedelta(days=5)
    _seed_day(session, over, [(60, "08:00"), (40, "14:00")])  # 100mg > 80mg cap
    ok = TODAY - timedelta(days=6)
    _seed_day(session, ok, [(40, "08:00")])
    session.flush()

    dates = [d["date"] for d in find_similar_days(session)]
    assert over not in dates
    assert ok in dates


def test_mirror_is_retrospective_and_ends_with_decision(session):
    set_cycle_start(session, TODAY - timedelta(days=23))
    for offset, doses, energy in [(28, [(20, "08:00"), (20, "14:00"), (20, "16:00")], 6),
                                  (56, [(20, "08:30"), (20, "13:00")], 3),
                                  (14, [(30, "08:00")], 7)]:
        _seed_day(session, TODAY - timedelta(days=offset), doses, energy=energy)
    session.flush()

    msg = mirror_message(session)
    assert "deine Entscheidung" in msg
    low = msg.lower()
    for phrase in FORBIDDEN_PHRASES:
        assert phrase not in low, f"recommendation language found: {phrase!r}"
    # shows multiple days, not one curated "best" day
    assert msg.count("•") >= 3


def test_mirror_with_no_history_is_gentle(session):
    msg = format_mirror(session, [])
    assert "deine" in msg.lower() or "Historie" in msg
    for phrase in FORBIDDEN_PHRASES:
        assert phrase not in msg.lower()
