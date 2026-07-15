"""Correlation engine (§9): deterministic, explainable pattern detection across
domains. No ML — condition-based mean comparisons over the last weeks, which
keeps every insight fully traceable ("on days with X, Y averaged ...").

Honesty rule: every check has a minimum-data threshold (MIN_DAYS_* constants,
roughly 2-4 weeks of consistent data per the brief). Below it, no insight is
emitted — silence beats fake certainty.
"""
from datetime import date, timedelta
from statistics import mean

from app.models import (
    Body, Cycle, ExternalContext, Faith, Insight, Mood, Relationship, Sleep,
    Social, Stress,
)
from app.services.cycle import cycle_info

LOOKBACK_DAYS = 42          # 6 weeks of history feed the analysis
MIN_GROUP = 3               # min days per comparison group
MIN_DELTA = 1.0             # min mean difference (on 1-10 scales) worth reporting


def _mood_by_date(session, since: date) -> dict:
    rows = session.query(Mood).filter(Mood.date >= since).all()
    out: dict = {}
    for r in rows:  # last entry of a day wins
        out[r.date] = r
    return out


def _sleep_by_date(session, since: date) -> dict:
    return {r.date: r for r in session.query(Sleep).filter(Sleep.date >= since).all()}


def _phase_of(session, day: date, cycle_rows: dict) -> str | None:
    if day in cycle_rows and cycle_rows[day].phase:
        return cycle_rows[day].phase
    info = cycle_info(session, day)
    return info["phase"] if info else None


# ── individual checks (each returns an insight dict or None) ─────────────────

def check_movement_energy(session, since: date) -> dict | None:
    """§9.1 positive correlate: movement days vs. energy."""
    moods = _mood_by_date(session, since)
    active_days = {
        r.date for r in session.query(Body).filter(Body.date >= since).all()
        if r.physical_activity
    }
    with_move = [m.energy_score for d, m in moods.items() if d in active_days and m.energy_score]
    without = [m.energy_score for d, m in moods.items() if d not in active_days and m.energy_score]
    if len(with_move) < MIN_GROUP or len(without) < MIN_GROUP:
        return None
    delta = mean(with_move) - mean(without)
    if delta < MIN_DELTA:
        return None
    return {
        "type": "correlation", "domains": ["body", "mood"],
        "confidence": "medium" if len(with_move) + len(without) < 14 else "high",
        "content": (
            f"An Tagen mit Bewegung war deine Energie im Schnitt {delta:.1f} Punkte höher "
            f"({mean(with_move):.1f} vs. {mean(without):.1f}, "
            f"{len(with_move)} Bewegungstage / {len(without)} ohne)."
        ),
    }


def check_sleep_mood_next_day(session, since: date) -> dict | None:
    """§9.2 absence effect: <6h sleep → next-day mood below personal average."""
    moods = _mood_by_date(session, since)
    sleeps = _sleep_by_date(session, since)
    all_scores = [m.mood_score for m in moods.values() if m.mood_score]
    if len(all_scores) < 10:
        return None
    avg = mean(all_scores)
    short_next = [
        moods[d + timedelta(days=1)].mood_score
        for d, s in sleeps.items()
        if s.hours is not None and s.hours < 6
        and (d + timedelta(days=1)) in moods and moods[d + timedelta(days=1)].mood_score
    ]
    if len(short_next) < MIN_GROUP:
        return None
    below = sum(1 for v in short_next if v < avg)
    if below / len(short_next) < 0.7:
        return None
    return {
        "type": "correlation", "domains": ["sleep", "mood"],
        "confidence": "medium" if len(short_next) < 6 else "high",
        "content": (
            f"Nach Nächten unter 6h Schlaf lag deine Stimmung am Folgetag in "
            f"{below} von {len(short_next)} Fällen unter deinem Schnitt ({avg:.1f}/10)."
        ),
    }


def check_luteal_pattern(session, since: date) -> dict | None:
    """§9.3 cycle overlay: conflicts and energy lows clustering in the luteal phase."""
    moods = _mood_by_date(session, since)
    cycle_rows = {r.date: r for r in session.query(Cycle).filter(Cycle.date >= since).all()}
    conflicts = session.query(Relationship).filter(
        Relationship.date >= since, Relationship.is_conflict == True,  # noqa: E712
    ).all()

    luteal_energy, other_energy = [], []
    for d, m in moods.items():
        if not m.energy_score:
            continue
        (luteal_energy if _phase_of(session, d, cycle_rows) == "luteal" else other_energy).append(m.energy_score)
    if len(luteal_energy) < MIN_GROUP or len(other_energy) < MIN_GROUP:
        return None

    luteal_conflicts = sum(
        1 for c in conflicts if _phase_of(session, c.date, cycle_rows) == "luteal"
    )
    delta = mean(other_energy) - mean(luteal_energy)
    parts = []
    if delta >= MIN_DELTA:
        parts.append(
            f"deine Energie ist dort im Schnitt {delta:.1f} Punkte niedriger "
            f"({mean(luteal_energy):.1f} vs. {mean(other_energy):.1f})"
        )
    if conflicts and luteal_conflicts / len(conflicts) >= 0.5 and len(conflicts) >= MIN_GROUP:
        parts.append(f"{luteal_conflicts} von {len(conflicts)} Konflikten fielen in diese Phase")
    if not parts:
        return None
    return {
        "type": "correlation", "domains": ["cycle", "mood", "relationships"],
        "confidence": "medium",
        "content": "In der lutealen Phase zeigt sich ein Muster: " + ", und ".join(parts) + ".",
    }


def check_trigger_chain_flare(session, since: date) -> dict | None:
    """§9.4 trigger chain: pressure drop + short sleep + luteal vs. endo flares."""
    flares = session.query(Cycle).filter(
        Cycle.date >= since, Cycle.endometriosis_flare == True,  # noqa: E712
    ).all()
    if len(flares) < MIN_GROUP:
        return None
    sleeps = _sleep_by_date(session, since)
    ext = {r.date: r for r in session.query(ExternalContext).filter(ExternalContext.date >= since).all()}

    matches = 0
    for f in flares:
        factors = 0
        prev = f.date - timedelta(days=1)
        if f.phase == "luteal":
            factors += 1
        if prev in sleeps and sleeps[prev].hours is not None and sleeps[prev].hours < 6.5:
            factors += 1
        if f.date in ext and ext[f.date].pressure_change is not None and ext[f.date].pressure_change <= -3:
            factors += 1
        if factors >= 2:
            matches += 1
    if matches / len(flares) < 0.6:
        return None
    return {
        "type": "correlation", "domains": ["cycle", "sleep", "external_context"],
        "confidence": "medium",
        "content": (
            f"Bei {matches} von {len(flares)} Endometriose-Flares kamen mindestens zwei dieser "
            "Faktoren zusammen: luteale Phase, wenig Schlaf in der Nacht davor, Luftdruckabfall."
        ),
    }


def check_conflict_sleep(session, since: date) -> dict | None:
    """§9.5 relationship mapping: conflicts vs. short sleep the night before."""
    conflicts = session.query(Relationship).filter(
        Relationship.date >= since, Relationship.is_conflict == True,  # noqa: E712
    ).all()
    sleeps = _sleep_by_date(session, since)
    if len(conflicts) < MIN_GROUP or len(sleeps) < 7:
        return None
    short = [
        c for c in conflicts
        if c.date in sleeps and sleeps[c.date].hours is not None and sleeps[c.date].hours < 6.5
    ]
    rated = [c for c in conflicts if c.date in sleeps and sleeps[c.date].hours is not None]
    if len(rated) < MIN_GROUP or len(short) / len(rated) < 0.6:
        return None
    persons = {c.person for c in short if c.person}
    who = f" (v.a. mit {', '.join(persons)})" if persons else ""
    return {
        "type": "correlation", "domains": ["relationships", "sleep"],
        "confidence": "medium",
        "content": (
            f"{len(short)} von {len(rated)} Konflikten{who} fielen auf Tage, "
            "an denen du in der Nacht davor wenig geschlafen hast."
        ),
    }


def check_stress_context(session, since: date) -> dict | None:
    """§9.6 stress↔mood↔context: which stressors coincide with mood/sleep dips."""
    stress_rows = session.query(Stress).filter(Stress.date >= since).all()
    moods = _mood_by_date(session, since)
    rated = [s for s in stress_rows if s.stress_level]
    if len(rated) < 5:
        return None

    stressor_days: dict[str, list] = {}
    for s in rated:
        for name in (s.stressors or []):
            stressor_days.setdefault(name, []).append(s)
    if not stressor_days:
        return None
    top_name, top_rows = max(stressor_days.items(), key=lambda kv: mean(r.stress_level for r in kv[1]))
    if len(top_rows) < MIN_GROUP:
        return None
    top_stress = mean(r.stress_level for r in top_rows)
    mood_on = [moods[r.date].mood_score for r in top_rows if r.date in moods and moods[r.date].mood_score]
    mood_note = ""
    all_scores = [m.mood_score for m in moods.values() if m.mood_score]
    if mood_on and all_scores and mean(mood_on) < mean(all_scores) - 0.8:
        mood_note = f" An genau diesen Tagen lag auch deine Stimmung niedriger ({mean(mood_on):.1f} vs. Schnitt {mean(all_scores):.1f})."
    return {
        "type": "correlation", "domains": ["stress", "mood"],
        "confidence": "medium",
        "content": (
            f"Dein Stress war an Tagen mit dem Thema „{top_name}“ am höchsten "
            f"(Ø {top_stress:.1f}/10 an {len(top_rows)} Tagen).{mood_note}"
        ),
    }


def check_social_absence(session, since: date) -> dict | None:
    """§9.7 social absence: long stretches without real contact."""
    socials = {r.date: r for r in session.query(Social).filter(Social.date >= since).all()}
    if len(socials) < 10:
        return None
    days_sorted = sorted(socials)
    streak = best_streak = 0
    for d in days_sorted:
        r = socials[d]
        no_real = not r.met_people and not (r.contact_type and "persönlich" in (r.contact_type or []))
        streak = streak + 1 if no_real else 0
        best_streak = max(best_streak, streak)
    if best_streak < 5:
        return None
    return {
        "type": "correlation", "domains": ["social", "mood"],
        "confidence": "medium",
        "content": (
            f"Es gab eine Phase von {best_streak} Tagen ohne echten persönlichen Kontakt. "
            "Solche Strecken sind bei dir ein bekannter Stimmungs-Trigger — behalte ich im Blick."
        ),
    }


def check_faith_mood(session, since: date) -> dict | None:
    """§9.8 faith: weeks with regular practice vs. mood/conflicts."""
    faith_days = {r.date for r in session.query(Faith).filter(Faith.date >= since).all()}
    moods = _mood_by_date(session, since)
    if len(moods) < 14:
        return None
    with_f = [m.mood_score for d, m in moods.items() if d in faith_days and m.mood_score]
    without = [m.mood_score for d, m in moods.items() if d not in faith_days and m.mood_score]
    if len(with_f) < MIN_GROUP or len(without) < MIN_GROUP:
        return None
    delta = mean(with_f) - mean(without)
    if abs(delta) < MIN_DELTA:
        return None
    direction = "höher" if delta > 0 else "niedriger"
    return {
        "type": "correlation", "domains": ["faith", "mood"],
        "confidence": "medium",
        "content": (
            f"An Tagen mit Glaubenspraxis lag deine Stimmung im Schnitt {abs(delta):.1f} Punkte "
            f"{direction} ({mean(with_f):.1f} vs. {mean(without):.1f})."
        ),
    }


def check_belief_themes(session, since: date) -> dict | None:
    """Recurring hindering beliefs: same theme surfacing again and again is the
    psychological pattern worth mirroring — with an example, never a diagnosis."""
    from app.models import Belief
    beliefs = session.query(Belief).filter(
        Belief.date >= since, Belief.polarity == "hinderlich",
    ).all()
    if len(beliefs) < 3:
        return None
    themes = [b.theme for b in beliefs if b.theme]
    if not themes:
        return None
    top = max(set(themes), key=themes.count)
    count = themes.count(top)
    if count < 3:
        return None
    example = next((b.statement for b in reversed(beliefs) if b.theme == top), "")
    return {
        "type": "correlation", "domains": ["beliefs"],
        "confidence": "medium",
        "content": (
            f"In deinen Check-ins taucht wiederholt ein hinderlicher Glaubenssatz zum Thema "
            f"„{top}“ auf ({count}× in den letzten Wochen), zuletzt sinngemäß: „{example}“. "
            f"Nur ein Spiegel — vielleicht magst du da mal bewusst hinschauen."
        ),
    }


ALL_CHECKS = [
    check_movement_energy,
    check_sleep_mood_next_day,
    check_luteal_pattern,
    check_trigger_chain_flare,
    check_conflict_sleep,
    check_stress_context,
    check_social_absence,
    check_faith_mood,
    check_belief_themes,
]


def run_analysis(session, persist: bool = True) -> list[dict]:
    """Run all checks; optionally persist new insights (skipping near-duplicates
    of insights from the last 14 days so weekly runs don't repeat themselves)."""
    since = date.today() - timedelta(days=LOOKBACK_DAYS)
    findings = [f for check in ALL_CHECKS if (f := check(session, since))]

    from app.services.habits import habit_findings
    findings.extend(habit_findings(session))

    if persist:
        recent = session.query(Insight).filter(
            Insight.created_at >= date.today() - timedelta(days=14)
        ).all()
        recent_texts = {i.content[:60] for i in recent}
        for f in findings:
            if f["content"][:60] in recent_texts:
                continue
            session.add(Insight(
                type=f["type"], content=f["content"],
                confidence=f["confidence"], domains_involved=f["domains"],
            ))
    return findings


# ── proactive pattern alert (§9 end): known critical combination today ──────

def todays_risk_factors(session) -> list[str]:
    """Which of the known heavy-day factors apply today: luteal + short sleep + full calendar."""
    today = date.today()
    factors = []
    info = cycle_info(session, today)
    if info and info["phase"] == "luteal":
        factors.append("luteale Phase")
    sleep = session.query(Sleep).filter_by(date=today).first() or \
        session.query(Sleep).filter_by(date=today - timedelta(days=1)).first()
    if sleep and sleep.hours is not None and sleep.hours < 6:
        factors.append("wenig Schlaf")
    ext = session.query(ExternalContext).filter_by(date=today).first()
    if ext and ext.calendar and ext.calendar.get("event_count", 0) >= 4:
        factors.append("voller Kalender")
    if ext and ext.pressure_change is not None and ext.pressure_change <= -5:
        factors.append("deutlicher Luftdruckabfall")
    return factors


def pattern_alert(session) -> str | None:
    """Gentle heads-up when ≥3 known factors coincide (no fear language, §9b rules)."""
    factors = todays_risk_factors(session)
    if len(factors) < 3:
        return None
    return (
        f"Kurzer Hinweis: Heute treffen {len(factors)} Faktoren zusammen, die bei dir "
        f"in der Vergangenheit oft einen anstrengenden Tag ergeben haben "
        f"({', '.join(factors)}). Vielleicht heute Abend bewusst Raum einplanen. 💛"
    )
