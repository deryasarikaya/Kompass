"""Context loader (§8): everything the LLM needs to extract and respond
context-aware — date, cycle state, last known values, external context, recent
knowledge. Returned both as a dict (for logic) and as compact German text
(for prompts).
"""
from datetime import date, datetime, timedelta

from app.models import (
    ExternalContext, Knowledge, Medication, Mood, Sleep, Social, Stress,
)
from app.services.cycle import cycle_info


def load_context(session, on_date: date | None = None) -> dict:
    on_date = on_date or date.today()

    last_sleep = (
        session.query(Sleep).filter(Sleep.date >= on_date - timedelta(days=2))
        .order_by(Sleep.date.desc()).first()
    )
    meds_today = (
        session.query(Medication).filter_by(date=on_date)
        .order_by(Medication.intake_order).all()
    )
    last_mood = (
        session.query(Mood).filter(Mood.date >= on_date - timedelta(days=3))
        .order_by(Mood.date.desc()).first()
    )
    last_stress = (
        session.query(Stress).filter(Stress.date >= on_date - timedelta(days=3))
        .order_by(Stress.date.desc()).first()
    )
    last_social = (
        session.query(Social).filter(Social.date >= on_date - timedelta(days=7))
        .order_by(Social.date.desc()).first()
    )
    ext = session.query(ExternalContext).filter_by(date=on_date).first()
    recent_knowledge = (
        session.query(Knowledge).order_by(Knowledge.extracted_at.desc()).limit(15).all()
    )

    return {
        "date": on_date,
        "cycle": cycle_info(session, on_date),
        "last_sleep": last_sleep,
        "meds_today": meds_today,
        "last_mood": last_mood,
        "last_stress": last_stress,
        "last_social": last_social,
        "external": ext,
        "knowledge": recent_knowledge,
    }


def context_as_text(ctx: dict, include_knowledge: bool = False) -> str:
    """Render context as compact German lines for the system prompt."""
    lines = [f"Datum: {ctx['date'].strftime('%A, %d.%m.%Y')}"]

    if ctx["cycle"]:
        lines.append(f"Zyklus: Tag {ctx['cycle']['cycle_day']} ({ctx['cycle']['phase']})")
    if ctx["last_sleep"]:
        s = ctx["last_sleep"]
        lines.append(f"Letzter Schlaf ({s.date.strftime('%d.%m.')}): {s.hours}h, Qualität {s.quality}/10")
    if ctx["meds_today"]:
        doses = ", ".join(
            f"{int(m.dose_mg)}mg @ {m.taken_at or '?'}" for m in ctx["meds_today"] if m.dose_mg
        )
        total = sum(m.dose_mg or 0 for m in ctx["meds_today"])
        lines.append(f"Elvanse heute bereits geloggt: {doses} (gesamt {int(total)}mg)")
    else:
        lines.append("Elvanse heute: noch keine Einnahme geloggt")
    if ctx["last_mood"]:
        m = ctx["last_mood"]
        lines.append(
            f"Letzte Stimmung ({m.date.strftime('%d.%m.')}): Stimmung {m.mood_score}/10, "
            f"Energie {m.energy_score}/10"
        )
    if ctx["last_stress"] and ctx["last_stress"].stress_level:
        lines.append(f"Letztes Stresslevel: {ctx['last_stress'].stress_level}/10")
    if ctx["external"]:
        w = ctx["external"].weather or {}
        if w:
            lines.append(
                f"Wetter: {w.get('temp')}°C, {w.get('condition', '')}, Luftdruck {w.get('pressure')} hPa"
                + (f" (Δ {ctx['external'].pressure_change:+.0f} hPa zum Vortag)"
                   if ctx["external"].pressure_change is not None else "")
            )
        cal = ctx["external"].calendar or {}
        if cal:
            lines.append(f"Kalender heute: {cal.get('event_count', 0)} Termine"
                         + (f" ({', '.join(cal.get('titles', [])[:4])})" if cal.get("titles") else ""))

    if include_knowledge and ctx["knowledge"]:
        lines.append("\nBekannte Themen aus Deryas Leben (Wissensbasis):")
        for k in ctx["knowledge"]:
            lines.append(f"- [{k.category or 'Notiz'}] {k.content}")

    return "\n".join(lines)


def local_now(tz_name: str = "Europe/Berlin") -> datetime:
    from zoneinfo import ZoneInfo
    return datetime.now(ZoneInfo(tz_name))
