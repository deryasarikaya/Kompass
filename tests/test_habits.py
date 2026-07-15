"""Habit tracking: commands, weekday abort pattern, barrier analysis — and the
tone rules (mirror + suggestion, never guilt language)."""
from datetime import date, timedelta

from app.models import Checkin, Habit, HabitLog
from app.services.extraction import persist
from app.services.habits import (
    add_habit, habit_findings, list_habits, remove_habit, top_barrier,
    weekday_pattern,
)

TODAY = date.today()


def _make_habit(session, name="Bewegung") -> Habit:
    session.add(Habit(name=name))
    session.flush()
    return session.query(Habit).filter_by(name=name).one()


def test_add_list_remove_habit(session):
    msg = add_habit(session, "Abendspaziergang")
    session.flush()
    assert "Abendspaziergang" in msg
    assert "Abendspaziergang" in list_habits(session)

    msg = remove_habit(session, "abendspaz")
    session.flush()
    assert "nicht mehr" in msg
    assert session.query(Habit).filter_by(name="Abendspaziergang").one().active is False


def test_add_existing_habit_is_idempotent(session):
    add_habit(session, "Sport")
    session.flush()
    msg = add_habit(session, "Sport")
    assert "schon" in msg
    assert session.query(Habit).count() == 1


def test_weekday_pattern_detects_wednesday_aborts(session):
    habit = _make_habit(session)
    # 6 weeks: done every day except Wednesdays
    for offset in range(42):
        d = TODAY - timedelta(days=offset)
        session.add(HabitLog(habit_id=habit.id, date=d, done=d.weekday() != 2))
    session.flush()

    pattern = weekday_pattern(session, habit, TODAY - timedelta(days=42))
    assert pattern is not None
    assert pattern["weekday"] == "Mittwoch"

    findings = habit_findings(session)
    weekday_finding = next(f for f in findings if "Mittwoch" in f["content"])
    # tone: suggestion, not verdict
    assert "Magst du" in weekday_finding["content"]
    assert "Kein Vorwurf" in weekday_finding["content"]
    for bad in ("musst", "Versagen", "schon wieder", "Disziplinlosigkeit"):
        assert bad not in weekday_finding["content"]


def test_no_pattern_when_habit_rarely_happens_at_all(session):
    """A habit skipped ~every day has no *weekday* pattern — that would be noise."""
    habit = _make_habit(session)
    for offset in range(28):
        session.add(HabitLog(habit_id=habit.id, date=TODAY - timedelta(days=offset), done=False))
    session.flush()
    assert weekday_pattern(session, habit, TODAY - timedelta(days=42)) is None


def test_top_barrier_needs_minimum_data(session):
    habit = _make_habit(session)
    session.add(HabitLog(habit_id=habit.id, date=TODAY, done=False, barrier_category="Müdigkeit"))
    session.flush()
    assert top_barrier(session, habit, TODAY - timedelta(days=42)) is None  # only 1 skip

    for offset in (1, 2, 3):
        session.add(HabitLog(habit_id=habit.id, date=TODAY - timedelta(days=offset),
                             done=False, barrier_category="Müdigkeit"))
    session.flush()
    assert top_barrier(session, habit, TODAY - timedelta(days=42)) == ("Müdigkeit", 4)


def test_extraction_logs_habit_with_fuzzy_name(session):
    _make_habit(session, "Sport machen")
    checkin = Checkin(raw_transcript="t", type="evening")
    session.add(checkin)
    session.flush()

    extracted = {"habits": [{"name": "Sport", "done": False,
                             "skip_reason": "war zu müde", "barrier_category": "Müdigkeit"}]}
    saved = persist(session, extracted, checkin, TODAY)
    session.flush()

    assert "habits" in saved
    log = session.query(HabitLog).one()
    assert log.done is False and log.barrier_category == "Müdigkeit"


def test_extraction_ignores_untracked_habits(session):
    checkin = Checkin(raw_transcript="t", type="evening")
    session.add(checkin)
    session.flush()
    saved = persist(session, {"habits": [{"name": "Rauchen", "done": True}]}, checkin, TODAY)
    session.flush()
    assert "habits" not in saved
    assert session.query(HabitLog).count() == 0
