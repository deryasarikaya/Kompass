"""Elvanse historical mirror (§7a/7b): find past days similar to today and show
what Derya took then and how it went.

HARD RULES (enforced here in code, not only in prompts):
- Purely retrospective wording; the output template contains no recommendation
  language and always ends with "Deine Entscheidung."
- Always up to 3 days, ranked ONLY by similarity to today — never by outcome
  ("best day" ranking is exactly the optimizer this must not be).
- Days outside the doctor-approved 20-80mg/day range are excluded from mirroring.

Similarity score (weighted, per §7b — no ML needed at this scale):
    cycle phase   0.45   (most important factor)
    calendar load 0.20
    sleep         0.25
    pressure      0.10
"""
from datetime import date, timedelta

from app.config import config
from app.models import Cycle, ExternalContext, Medication, Mood, Sleep
from app.services.calendar_svc import event_count_for
from app.services.cycle import cycle_info

WEIGHTS = {"phase": 0.45, "calendar": 0.20, "sleep": 0.25, "pressure": 0.10}
PHASE_ORDER = ["menstrual", "follicular", "ovulatory", "luteal"]


def day_profile(session, on_date: date) -> dict:
    """Comparable profile of a day: phase, calendar load, sleep, pressure."""
    cyc = session.query(Cycle).filter_by(date=on_date).first()
    if cyc and cyc.phase:
        phase = cyc.phase
    else:
        info = cycle_info(session, on_date)
        phase = info["phase"] if info else None

    sleep = session.query(Sleep).filter_by(date=on_date).first()
    ext = session.query(ExternalContext).filter_by(date=on_date).first()
    return {
        "date": on_date,
        "phase": phase,
        "events": event_count_for(session, on_date),
        "sleep_hours": sleep.hours if sleep else None,
        "pressure": (ext.weather or {}).get("pressure") if ext and ext.weather else None,
    }


def similarity(today: dict, other: dict) -> float:
    """0..1 weighted similarity. Missing data on either side scores that factor 0.5
    (unknown ≠ dissimilar, but also no evidence of similarity)."""
    score = 0.0

    if today["phase"] and other["phase"]:
        if today["phase"] == other["phase"]:
            s = 1.0
        else:
            dist = abs(PHASE_ORDER.index(today["phase"]) - PHASE_ORDER.index(other["phase"]))
            s = max(0.0, 1.0 - dist / 3 * 1.5)  # adjacent phases keep a little credit
    else:
        s = 0.5
    score += WEIGHTS["phase"] * s

    diff = abs(today["events"] - other["events"])
    score += WEIGHTS["calendar"] * max(0.0, 1.0 - diff / 4)

    if today["sleep_hours"] is not None and other["sleep_hours"] is not None:
        s = max(0.0, 1.0 - abs(today["sleep_hours"] - other["sleep_hours"]) / 4)
    else:
        s = 0.5
    score += WEIGHTS["sleep"] * s

    if today["pressure"] is not None and other["pressure"] is not None:
        s = max(0.0, 1.0 - abs(today["pressure"] - other["pressure"]) / 30)
    else:
        s = 0.5
    score += WEIGHTS["pressure"] * s

    return round(score, 3)


def find_similar_days(session, top_n: int = 3, lookback_days: int = 180) -> list[dict]:
    """Past days WITH medication logs, ranked by similarity to today (never by outcome)."""
    today = date.today()
    today_profile = day_profile(session, today)

    candidates = (
        session.query(Medication.date)
        .filter(Medication.date < today, Medication.date >= today - timedelta(days=lookback_days))
        .distinct().all()
    )

    scored = []
    for (day,) in candidates:
        meds = session.query(Medication).filter_by(date=day).order_by(Medication.intake_order).all()
        total = sum(m.dose_mg or 0 for m in meds)
        # only mirror days inside the doctor-approved range (§7a rule 6)
        if not (config.ELVANSE_MIN_DAILY_MG <= total <= config.ELVANSE_MAX_DAILY_MG):
            continue
        profile = day_profile(session, day)
        mood = session.query(Mood).filter_by(date=day).order_by(Mood.id.desc()).first()
        scored.append({
            "date": day,
            "score": similarity(today_profile, profile),
            "profile": profile,
            "meds": meds,
            "total_mg": total,
            "mood": mood,
        })

    scored.sort(key=lambda d: d["score"], reverse=True)
    return scored[:top_n]


def format_mirror(session, days: list[dict]) -> str:
    """Render the mirror message — retrospective only, closing with 'Deine Entscheidung.'"""
    today_p = day_profile(session, date.today())
    header_bits = []
    if today_p["phase"]:
        info = cycle_info(session)
        header_bits.append(f"Zyklustag {info['cycle_day']} ({today_p['phase']})")
    header_bits.append(f"{today_p['events']} Termine")
    if today_p["sleep_hours"] is not None:
        header_bits.append(f"{today_p['sleep_hours']:g}h Schlaf")
    header = "Heute: " + ", ".join(header_bits) + "."

    if not days:
        return (header + "\n\nNoch keine ähnlichen Tage mit Elvanse-Logs in deiner Historie — "
                "ich sammle weiter. Nach ein paar Wochen wird dieser Spiegel nützlich.")

    lines = [header, f"\n{len(days)} ähnliche Tage in deiner Historie:"]
    for d in days:
        split = " + ".join(
            f"{m.dose_mg:g}mg @ {m.taken_at or '?'}" for m in d["meds"] if m.dose_mg
        )
        outcome = []
        effects = [m.subjective_effect for m in d["meds"] if m.subjective_effect]
        if effects:
            outcome.append(f"Wirkung {round(sum(effects) / len(effects))}/10")
        wear_offs = [m.perceived_wear_off for m in d["meds"] if m.perceived_wear_off]
        if wear_offs:
            outcome.append(f"ließ nach ~{wear_offs[-1]}")
        if d["mood"]:
            if d["mood"].energy_score:
                outcome.append(f"Energie {d['mood'].energy_score}/10")
            if d["mood"].mood_score:
                outcome.append(f"Stimmung {d['mood'].mood_score}/10")
        ctx_bits = []
        if d["profile"]["phase"]:
            ctx_bits.append(d["profile"]["phase"])
        ctx_bits.append(f"{d['profile']['events']} Termine")
        if d["profile"]["sleep_hours"] is not None:
            ctx_bits.append(f"{d['profile']['sleep_hours']:g}h Schlaf")
        lines.append(
            f"• {d['date'].strftime('%d.%m.')} ({', '.join(ctx_bits)}): "
            f"{d['total_mg']:g}mg gesamt — {split}."
            + (f" Danach: {', '.join(outcome)}." if outcome else "")
        )
    lines.append("\nDas sind deine eigenen Tage zum Vergleich – deine Entscheidung.")
    return "\n".join(lines)


def mirror_message(session) -> str:
    return format_mirror(session, find_similar_days(session))
