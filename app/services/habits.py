"""Habit tracking with barrier analysis.

Habits are created explicitly ("gewohnheit neu Sport") — never auto-created from
speech, so the list stays intentional. Daily check-ins log them via extraction;
a skipped habit without a reason triggers the gentle "why?" follow-up (§8 reply
flow). Over weeks, this module looks for *structural* barriers: weekday abort
patterns and recurring barrier categories.

Tone rules apply (§9b): findings are mirrors plus a suggestion phrased as a
question ("magst du dort das Ziel kleiner machen?") — never a verdict, never
streak pressure. A skipped day is a data point.
"""
from datetime import date, timedelta

from app.models import Habit, HabitLog

LOOKBACK_DAYS = 42
WEEKDAYS_DE = ["Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag"]

MIN_WEEKDAY_LOGS = 3      # min logs on one weekday before a pattern is named
SKIP_RATE_THRESHOLD = 0.7  # that weekday must be skipped ≥70% of the time


# ── commands (WhatsApp) ──────────────────────────────────────────────────────

def add_habit(session, name: str) -> str:
    name = name.strip()
    if not name:
        return "Wie soll die Gewohnheit heißen? Z.B.: gewohnheit neu Abendspaziergang"
    existing = session.query(Habit).filter(Habit.name.ilike(name)).first()
    if existing:
        if existing.active:
            return f"„{existing.name}“ tracke ich schon."
        existing.active = True
        return f"„{existing.name}“ ist wieder aktiv."
    session.add(Habit(name=name))
    return (f"Okay, ich tracke jetzt „{name}“. Erwähn es einfach in deinen Check-ins — "
            "ich frage nicht jeden Tag danach.")


def remove_habit(session, name: str) -> str:
    habit = session.query(Habit).filter(Habit.name.ilike(f"%{name.strip()}%")).first()
    if not habit:
        return f"„{name}“ kenne ich nicht. Schreib *gewohnheiten* für die Liste."
    habit.active = False
    return f"„{habit.name}“ tracke ich nicht mehr. Die alten Daten bleiben erhalten."


def list_habits(session) -> str:
    habits = session.query(Habit).filter_by(active=True).all()
    if not habits:
        return ("Noch keine Gewohnheiten. Leg eine an mit: gewohnheit neu <Name> — "
                "z.B. „gewohnheit neu Bewegung“.")
    since = date.today() - timedelta(days=14)
    lines = ["Deine Gewohnheiten (letzte 14 Tage):"]
    for h in habits:
        logs = session.query(HabitLog).filter(
            HabitLog.habit_id == h.id, HabitLog.date >= since,
        ).all()
        done = sum(1 for l in logs if l.done)
        lines.append(f"• {h.name}: {done}× gemacht, {len(logs) - done}× ausgelassen"
                     + ("" if logs else " (noch nichts geloggt)"))
    return "\n".join(lines)


# ── barrier analysis ─────────────────────────────────────────────────────────

def weekday_pattern(session, habit: Habit, since: date) -> dict | None:
    """Detect a weekday on which this habit is skipped disproportionately often."""
    logs = session.query(HabitLog).filter(
        HabitLog.habit_id == habit.id, HabitLog.date >= since,
    ).all()
    if len(logs) < 7:
        return None
    overall_skip = sum(1 for l in logs if not l.done) / len(logs)
    if overall_skip > 0.85:  # habit barely happens at all — a weekday pattern would be noise
        return None

    by_weekday: dict[int, list] = {}
    for l in logs:
        by_weekday.setdefault(l.date.weekday(), []).append(l)
    for wd, rows in by_weekday.items():
        if len(rows) < MIN_WEEKDAY_LOGS:
            continue
        skip_rate = sum(1 for r in rows if not r.done) / len(rows)
        if skip_rate >= SKIP_RATE_THRESHOLD and skip_rate > overall_skip + 0.2:
            return {
                "habit": habit.name, "weekday": WEEKDAYS_DE[wd],
                "skipped": sum(1 for r in rows if not r.done), "total": len(rows),
            }
    return None


def top_barrier(session, habit: Habit, since: date) -> tuple[str, int] | None:
    """Most frequent barrier category for this habit's skips."""
    logs = session.query(HabitLog).filter(
        HabitLog.habit_id == habit.id, HabitLog.date >= since,
        HabitLog.done == False,  # noqa: E712
    ).all()
    cats = [l.barrier_category for l in logs if l.barrier_category]
    if len(cats) < 3:
        return None
    top = max(set(cats), key=cats.count)
    return top, cats.count(top)


def habit_findings(session) -> list[dict]:
    """Structural barrier findings across all active habits — insight dicts in
    the same shape the correlation engine uses."""
    since = date.today() - timedelta(days=LOOKBACK_DAYS)
    findings = []
    for habit in session.query(Habit).filter_by(active=True).all():
        wp = weekday_pattern(session, habit, since)
        if wp:
            findings.append({
                "type": "correlation", "domains": ["habits"], "confidence": "medium",
                "content": (
                    f"„{wp['habit']}“ lässt du auffällig oft {wp['weekday']}s aus "
                    f"({wp['skipped']} von {wp['total']} {wp['weekday']}en). Kein Vorwurf — "
                    f"aber vielleicht passt die Gewohnheit an dem Tag nicht in dein Leben. "
                    f"Magst du sie {wp['weekday']}s bewusst kleiner machen oder streichen?"
                ),
            })
        tb = top_barrier(session, habit, since)
        if tb:
            cat, count = tb
            findings.append({
                "type": "correlation", "domains": ["habits"], "confidence": "medium",
                "content": (
                    f"Bei „{habit.name}“ war der häufigste Grund fürs Auslassen: {cat} "
                    f"({count}×). Das ist ein Hinweis, wo die eigentliche Stellschraube "
                    f"liegt — nicht bei der Disziplin."
                ),
            })
    return findings


def week_status(session, start: date, end: date) -> list[str]:
    """Per-habit weekly summary lines for the Sunday report."""
    lines = []
    for habit in session.query(Habit).filter_by(active=True).all():
        logs = session.query(HabitLog).filter(
            HabitLog.habit_id == habit.id,
            HabitLog.date >= start, HabitLog.date <= end,
        ).all()
        if not logs:
            continue
        done = sum(1 for l in logs if l.done)
        reasons = [l.barrier_category for l in logs if not l.done and l.barrier_category]
        line = f"  {habit.name}: {done}× gemacht, {len(logs) - done}× ausgelassen"
        if reasons:
            line += f" (meist: {max(set(reasons), key=reasons.count)})"
        lines.append(line)
    return lines
