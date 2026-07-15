"""Proactive assistant (§9b): plan ahead, remind, nudge — warm, never nagging.

Tone rules are structural here: every nudge is phrased as a suggestion
("magst du...", "täte dir gut"), never a command; and per rule 6 ("dosiert,
nicht nervig") pick_nudge() returns AT MOST ONE nudge per day, the most
important by fixed priority.
"""
from datetime import date, timedelta

from app.models import Body, Sleep, Social, Stress
from app.services.correlations import pattern_alert
from app.services.cycle import cycle_info, estimated_next_luteal_start


def _nudge_sleep(session, today: date) -> str | None:
    """3+ nights in a row under 6h → gentle sleep-care nudge."""
    rows = (
        session.query(Sleep).filter(Sleep.date >= today - timedelta(days=3))
        .order_by(Sleep.date.desc()).all()
    )
    short = [r for r in rows if r.hours is not None and r.hours < 6]
    if len(short) < 3:
        return None
    return (
        f"Das ist die {len(short)}. Nacht in Folge unter 6h. Bei dir hängt das "
        "erfahrungsgemäß mit Fokus und Reizbarkeit am Folgetag zusammen — heute "
        "früh ins Bett täte dir gut. 🌙"
    )


def _nudge_social(session, today: date) -> str | None:
    """7+ days without real contact → point OUTWARD to real people (§9b rule 2)."""
    rows = session.query(Social).filter(Social.date >= today - timedelta(days=7)).all()
    if len(rows) < 4:  # too little data to say anything
        return None
    had_contact = any(
        r.met_people or (r.contact_type and "persönlich" in (r.contact_type or []))
        for r in rows
    )
    if had_contact:
        return None
    return (
        "Du hattest über eine Woche keinen echten Kontakt zu Menschen. Das ist bei dir "
        "ein Muster, das auf die Stimmung schlägt. Gibt es jemanden, den du diese Woche "
        "treffen magst — auch nur auf einen Kaffee?"
    )


def _nudge_movement(session, today: date) -> str | None:
    """3+ days without logged movement."""
    rows = session.query(Body).filter(Body.date >= today - timedelta(days=3)).all()
    if len(rows) < 2:
        return None
    if any(r.physical_activity for r in rows):
        return None
    return (
        "Seit 3 Tagen keine Bewegung notiert. An deinen Bewegungstagen ist deine Energie "
        "meist spürbar besser — magst du morgen was Kleines einplanen? Ein Spaziergang zählt."
    )


def _nudge_overload(session, today: date) -> str | None:
    """Stress high for days AND the calendar packed → load-brake."""
    stress = session.query(Stress).filter(Stress.date >= today - timedelta(days=3)).all()
    high = [s for s in stress if s.stress_level and s.stress_level >= 7]
    if len(high) < 2:
        return None
    from app.models import ExternalContext
    ext = session.query(ExternalContext).filter_by(date=today).first()
    if not ext or not ext.calendar or ext.calendar.get("event_count", 0) < 4:
        return None
    return (
        "Dein Stresslevel ist seit Tagen hoch und heute ist der Kalender voll. "
        "Wollen wir kurz schauen: Was könnte diese Woche weg oder verschoben werden?"
    )


def _nudge_luteal_planning(session, today: date) -> str | None:
    """Luteal phase starting within 3-5 days → forward planning nudge."""
    start = estimated_next_luteal_start(session, today)
    if not start:
        return None
    days_until = (start - today).days
    if not (3 <= days_until <= 5):
        return None
    return (
        f"In {days_until} Tagen beginnt vermutlich deine luteale Phase. Bei dir wird's "
        "in der Kombination mit vollen Tagen oft eng — magst du in der Woche bewusst "
        "einen Tag leichter halten?"
    )


# Priority order: acute risk first, then sleep, overload, social, movement, planning.
NUDGES = [
    _nudge_sleep,
    _nudge_overload,
    _nudge_social,
    _nudge_movement,
    _nudge_luteal_planning,
]


def pick_nudge(session) -> str | None:
    """At most ONE nudge per call (§9b rule 6). Pattern alert wins if present."""
    alert = pattern_alert(session)
    if alert:
        return alert
    today = date.today()
    for nudge_fn in NUDGES:
        msg = nudge_fn(session, today)
        if msg:
            return msg
    return None


def status_overview(session) -> str:
    """'Wo stehe ich gerade?' — compact mirror of the last 7 days (§9b)."""
    from statistics import mean
    from app.models import Faith, Mood, Project, Relationship

    today = date.today()
    since = today - timedelta(days=7)
    lines = ["📍 Dein Standort, letzte 7 Tage:\n"]

    moods = session.query(Mood).filter(Mood.date >= since).all()
    if moods:
        ms = [m.mood_score for m in moods if m.mood_score]
        es = [m.energy_score for m in moods if m.energy_score]
        bits = []
        if ms:
            bits.append(f"Stimmung Ø {mean(ms):.1f}/10")
        if es:
            bits.append(f"Energie Ø {mean(es):.1f}/10")
        if bits:
            lines.append("• " + ", ".join(bits))
    stress = session.query(Stress).filter(Stress.date >= since).all()
    sl = [s.stress_level for s in stress if s.stress_level]
    if sl:
        lines.append(f"• Stress Ø {mean(sl):.1f}/10")
    sleeps = session.query(Sleep).filter(Sleep.date >= since).all()
    hours = [s.hours for s in sleeps if s.hours is not None]
    if hours:
        lines.append(f"• Schlaf Ø {mean(hours):.1f}h ({len(hours)} Nächte geloggt)")
    active = [b for b in session.query(Body).filter(Body.date >= since).all() if b.physical_activity]
    lines.append(f"• Bewegung: {len(active)} Tage" if active else "• Bewegung: nichts notiert")
    socials = session.query(Social).filter(Social.date >= since).all()
    real = [s for s in socials if s.met_people]
    if socials:
        lines.append(f"• Echter Kontakt: {len(real)} von {len(socials)} geloggten Tagen")
    info = cycle_info(session, today)
    if info:
        lines.append(f"• Zyklus: Tag {info['cycle_day']} ({info['phase']})")
    conflicts = session.query(Relationship).filter(
        Relationship.date >= since, Relationship.is_conflict == True,  # noqa: E712
    ).count()
    if conflicts:
        lines.append(f"• Konflikte: {conflicts}")
    faith = session.query(Faith).filter(Faith.date >= since).count()
    if faith:
        lines.append(f"• Glaubenspraxis: {faith} Tage")
    projects = session.query(Project).filter(Project.date >= since).all()
    worked = {p.project_name for p in projects if p.worked_today and p.project_name}
    if worked:
        lines.append(f"• Projekte bewegt: {', '.join(sorted(worked))}")

    if len(lines) == 1:
        return "Noch kaum Daten in den letzten 7 Tagen — schick mir einfach heute Abend eine Sprachnachricht, dann füllt sich das."
    return "\n".join(lines)
