"""Weekly report (§10): Sunday-evening mirror of the week — phrased as a
mirror, never a judgement. Assembled deterministically from the data, then the
strongest new patterns from the correlation engine are appended, and the whole
thing is passed through the persona LLM for warmth (with a plain-data fallback
if the LLM call fails).
"""
import logging
from datetime import date, timedelta
from statistics import mean

from app.models import (
    Body, Faith, Medication, Mood, Project, Relationship, Sleep, Social, Stress,
)
from app.services import llm
from app.services.correlations import run_analysis
from app.services.cycle import cycle_info
from app.services.persona import build_system_prompt

log = logging.getLogger(__name__)


def _spark(values: list, lo: int = 1, hi: int = 10) -> str:
    """Tiny text sparkline for 1-10 scales (WhatsApp has no charts)."""
    blocks = "▁▂▃▄▅▆▇█"
    out = ""
    for v in values:
        if v is None:
            out += "·"
        else:
            idx = int((min(max(v, lo), hi) - lo) / (hi - lo) * (len(blocks) - 1))
            out += blocks[idx]
    return out


def build_week_data(session, week_end: date | None = None) -> str:
    """Deterministic data section of the report."""
    end = week_end or date.today()
    start = end - timedelta(days=6)
    days = [start + timedelta(days=i) for i in range(7)]
    lines = [f"📊 Wochenreport {start.strftime('%d.%m.')} – {end.strftime('%d.%m.%Y')}\n"]

    moods = {m.date: m for m in session.query(Mood).filter(Mood.date >= start, Mood.date <= end).all()}
    mood_vals = [moods[d].mood_score if d in moods else None for d in days]
    energy_vals = [moods[d].energy_score if d in moods else None for d in days]
    if any(v is not None for v in mood_vals):
        lines.append(f"Stimmung  {_spark(mood_vals)}  (Mo–So)")
    if any(v is not None for v in energy_vals):
        lines.append(f"Energie   {_spark(energy_vals)}")

    stress_rows = session.query(Stress).filter(Stress.date >= start, Stress.date <= end).all()
    stress_by_day = {s.date: s for s in stress_rows}
    stress_vals = [stress_by_day[d].stress_level if d in stress_by_day else None for d in days]
    if any(v is not None for v in stress_vals):
        lines.append(f"Stress    {_spark(stress_vals)}")
        stressors = [s for r in stress_rows for s in (r.stressors or [])]
        if stressors:
            top = max(set(stressors), key=stressors.count)
            lines.append(f"  Häufigster Stressor: {top}")

    sleeps = [s for s in session.query(Sleep).filter(Sleep.date >= start, Sleep.date <= end).all()
              if s.hours is not None]
    if sleeps:
        lines.append(f"\n😴 Schlaf: Ø {mean(s.hours for s in sleeps):.1f}h über {len(sleeps)} Nächte"
                     + (f", {sum(1 for s in sleeps if s.hours < 6)}× unter 6h" if any(s.hours < 6 for s in sleeps) else ""))

    meds = session.query(Medication).filter(Medication.date >= start, Medication.date <= end).all()
    if meds:
        by_day: dict = {}
        for m in meds:
            by_day.setdefault(m.date, []).append(m)
        lines.append("\n💊 Elvanse-Protokoll:")
        for d in sorted(by_day):
            rows = sorted(by_day[d], key=lambda m: m.intake_order or 0)
            split = " + ".join(f"{m.dose_mg:g}mg@{m.taken_at or '?'}" for m in rows if m.dose_mg)
            total = sum(m.dose_mg or 0 for m in rows)
            lines.append(f"  {d.strftime('%a %d.%m.')}: {total:g}mg ({split})")

    info = cycle_info(session, end)
    if info:
        lines.append(f"\n🌙 Zyklus: aktuell Tag {info['cycle_day']} ({info['phase']})")

    active = [b for b in session.query(Body).filter(Body.date >= start, Body.date <= end).all()
              if b.physical_activity]
    if active:
        acts = [a.get("type", "?") for b in active for a in (b.physical_activity or [])]
        lines.append(f"🏃 Bewegung: {len(active)} Tage ({', '.join(acts[:5])})")
    else:
        lines.append("🏃 Bewegung: diese Woche nichts notiert (nur ein Datenpunkt, kein Urteil)")

    socials = session.query(Social).filter(Social.date >= start, Social.date <= end).all()
    if socials:
        real = sum(1 for s in socials if s.met_people)
        alone = [s.alone_time_hours for s in socials if s.alone_time_hours is not None]
        line = f"👥 Sozial: echter Kontakt an {real} von {len(socials)} geloggten Tagen"
        if alone:
            line += f", Ø Alleinzeit {mean(alone):.0f}h"
        lines.append(line)

    conflicts = session.query(Relationship).filter(
        Relationship.date >= start, Relationship.date <= end,
        Relationship.is_conflict == True,  # noqa: E712
    ).all()
    if conflicts:
        people = ", ".join({c.person for c in conflicts if c.person})
        lines.append(f"⚡ Konflikte: {len(conflicts)}" + (f" ({people})" if people else ""))

    faith = session.query(Faith).filter(Faith.date >= start, Faith.date <= end).all()
    if faith:
        practices = ", ".join({f.practice for f in faith if f.practice})
        lines.append(f"🙏 Glaube: {len(faith)} Tage ({practices})")

    projects = session.query(Project).filter(Project.date >= start, Project.date <= end).all()
    worked = {p.project_name for p in projects if p.worked_today and p.project_name}
    if worked:
        lines.append(f"🛠️ Projekte: {', '.join(sorted(worked))}")

    from app.services.habits import week_status
    habit_lines = week_status(session, start, end)
    if habit_lines:
        lines.append("\n🔁 Gewohnheiten:")
        lines.extend(habit_lines)

    from app.models import Belief
    beliefs = session.query(Belief).filter(Belief.date >= start, Belief.date <= end).all()
    if beliefs:
        hindering = [b for b in beliefs if b.polarity == "hinderlich"]
        strengthening = [b for b in beliefs if b.polarity == "stärkend"]
        line = f"🧠 Glaubenssätze: {len(hindering)} hinderliche, {len(strengthening)} stärkende"
        themes = [b.theme for b in hindering if b.theme]
        if themes:
            line += f" (häufigstes Thema: {max(set(themes), key=themes.count)})"
        lines.append(line)

    return "\n".join(lines)


def weekly_report(session) -> str:
    """Full report: data section + strongest new patterns + a warm two-sentence
    mirror paragraph from the persona LLM."""
    data_section = build_week_data(session)

    findings = run_analysis(session, persist=True)
    if findings:
        top = findings[:3]
        data_section += "\n\n🔍 Muster der Woche:\n" + "\n".join(f"• {f['content']}" for f in top)
    else:
        data_section += "\n\n🔍 Muster: Noch zu früh für belastbare neue Muster — ich beobachte weiter."

    try:
        task = (
            "AUFGABE: Unten steht Deryas Wochenreport (Daten + Muster). Schreib zwei kurze Teile:\n"
            "1. 2-3 Sätze Einordnung als Spiegel der Woche — was fällt auf, was verdient "
            "Anerkennung, was ist nur ein Datenpunkt. Keine Bewertung.\n"
            "2. Unter der Überschrift '🎯 Impulse für nächste Woche': maximal 2 konkrete, kleine "
            "Vorschläge für mehr Effektivität und Selbstfürsorge, DIREKT aus den Daten abgeleitet "
            "(z.B. an einem Muster oder einer Barriere ansetzend). Vorschlags-Sprache ('magst "
            "du...', 'wollen wir...'), umsetzbar in unter 15 Minuten Planungsaufwand. Wenn die "
            "Datenlage zu dünn ist: einen Impuls oder keinen — nichts erzwingen.\n"
            "Antworte NUR mit diesen beiden Teilen, ohne den Report zu wiederholen."
        )
        closing = llm.chat(build_system_prompt(session, task), data_section, temperature=0.6)
        return data_section + "\n\n" + closing.strip()
    except Exception:
        log.exception("report closing generation failed — sending data-only report")
        return data_section
