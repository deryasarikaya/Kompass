"""LLM extraction pipeline (§8): free-form German transcript → structured JSON
→ domain tables. Also classifies the message mode (check-in vs. conversation)
so the webhook can route to the thinking-partner flow (§12b).

The extraction prompt is deliberately permissive: extract only what is actually
said, leave everything else out. Missing data is a data point, not an error.
"""
import logging
from datetime import date as date_type

from app.models import (
    Belief, Body, Checkin, Cycle, Faith, Habit, HabitLog, Medication, Mood,
    Nutrition, Project, Relationship, Sleep, Social, Stress,
)
from app.services import llm
from app.services.context import context_as_text
from app.services.cycle import set_cycle_start

log = logging.getLogger(__name__)

EXTRACTION_SYSTEM = """Du bist die Extraktions-Engine von Kompass, einem persönlichen
Gesundheits- und Lebens-Tracker. Du bekommst die Transkription einer WhatsApp-Sprachnachricht
von Derya (auf Deutsch, frei gesprochen) plus Kontext.

AKTUELLER KONTEXT:
{context}

AUFGABE: Extrahiere ein JSON-Objekt mit GENAU diesen Top-Level-Keys (alle optional —
nimm NUR auf, was in der Nachricht wirklich vorkommt, erfinde nichts):

{{
  "mode": "checkin" | "conversation",   // "conversation" wenn die Nachricht überwiegend freies Nachdenken/Reden über ein Thema ist statt Tages-Bericht, oder Signalwörter wie "lass uns reden", "ich muss was loswerden", "Gespräch" fallen
  "mood": {{"mood_score": 1-10, "energy_score": 1-10, "stress_level": 1-10, "emotions": ["..."], "preoccupation": "...", "note": "..."}},
  "stress": {{"stress_level": 1-10, "stressors": ["..."], "body_signals": ["..."], "felt_capacity": 1-10, "notes": "..."}},
  "medication": [{{"substance": "Elvanse", "dose_mg": zahl, "taken_at": "HH:MM", "perceived_onset": "...", "perceived_wear_off": "...", "subjective_effect": 1-10, "notes": "..."}}],
  "sleep": {{"hours": zahl, "quality": 1-10, "notes": "..."}},
  "cycle": {{"period_started_today": true/false, "symptoms": ["..."], "endometriosis_flare": true/false, "flare_level": 1-10}},
  "body": {{"weight_kg": zahl, "physical_activity": [{{"type": "...", "duration_min": zahl, "intensity": "leicht|mittel|hoch"}}]}},
  "nutrition": {{"flags": {{"caffeine": "...", "sugar": "...", "alcohol": "..."}}, "meal_timing": "...", "notes": "..."}},
  "relationships": [{{"person": "...", "interaction_type": "Konflikt|positiv|neutral", "intensity": 1-10, "is_conflict": true/false, "notes": "..."}}],
  "social": {{"met_people": true/false, "contact_type": ["persönlich"|"Anruf"|"Nachricht"|"niemand"], "social_energy": 1-10, "alone_time_hours": zahl, "felt_isolated": true/false, "notes": "..."}},
  "faith": {{"practice": "Gebet|Bibel|Stille|Gemeinschaft", "duration_min": zahl, "closeness_felt": 1-10, "notes": "..."}},
  "projects": [{{"project_name": "...", "progress_note": "...", "worked_today": true/false, "blocker": "..."}}],
  "beliefs": [{{"statement": "...", "polarity": "hinderlich|stärkend|neutral", "theme": "Selbstwert|Leistung|Kontrolle|Beziehungen|Sicherheit|Glaube|Sonstiges", "quote": "..."}}],
  "habits": [{{"name": "...", "done": true/false, "skip_reason": "...", "barrier_category": "Müdigkeit|Zeit|Überforderung|Motivation|Ablenkung|Sonstiges"}}],
  "missing_domains": ["..."],   // wichtige Domains, die heute noch fehlen und nach denen sich EINE Rückfrage lohnen würde
  "followup_suggestion": "..."  // optional: die eine sinnvollste Rückfrage, kurz formuliert
}}

GETRACKTE GEWOHNHEITEN (nur diese in "habits" loggen, mit exakt diesem Namen):
{habits}

REGELN:
- Skalenwerte nur setzen, wenn Derya sie nennt oder klar impliziert ("richtig gut geschlafen" ≈ quality 8).
- Elvanse: JEDE Einnahme als eigenes Objekt im Array (sie splittet über den Tag).
- Emotionen granular übernehmen (überfordert, hyperfokussiert, zufrieden ...), nicht auf gut/schlecht reduzieren.
- "meine Tage haben angefangen" o.ä. → cycle.period_started_today = true.
- beliefs: nur echte Glaubenssätze/innere Überzeugungen, die in der Nachricht durchklingen
  ("ich schaffe das nie", "ich muss immer für alle da sein", "ich kann das"). statement als
  Ich-Satz paraphrasieren, quote = die Originalworte. KEINE Diagnosen, keine Interpretation
  über das Gesagte hinaus. Nichts erfinden — wenn keiner erkennbar ist, Feld weglassen.
- habits: nur loggen, wenn eine getrackte Gewohnheit erkennbar erwähnt wird (getan oder
  ausgelassen). Wurde sie ausgelassen und ein Grund genannt → skip_reason wörtlich + passende
  barrier_category. Ausgelassen OHNE Grund → skip_reason leer lassen und in
  followup_suggestion eine sanfte Warum-Frage vorschlagen.
- missing_domains: maximal 2, priorisiere was für Muster-Erkennung am wertvollsten wäre.
- Antworte NUR mit dem JSON-Objekt."""


def extract(session, transcript: str, ctx: dict) -> dict:
    """Run LLM extraction over a transcript. Returns the parsed dict ({} on failure)."""
    from app.models import Habit
    habits = session.query(Habit).filter_by(active=True).all()
    habit_list = "\n".join(f"- {h.name}" for h in habits) or "(keine — Feld \"habits\" weglassen)"
    system = EXTRACTION_SYSTEM.format(context=context_as_text(ctx), habits=habit_list)
    return llm.chat_json(system, transcript)


def persist(session, extracted: dict, checkin: Checkin, on_date: date_type) -> list[str]:
    """Write extracted domains to their tables. Returns the list of saved domains."""
    saved: list[str] = []
    cid = checkin.id

    if extracted.get("mood"):
        d = extracted["mood"]
        session.add(Mood(
            checkin_id=cid, date=on_date,
            mood_score=_int(d.get("mood_score")), energy_score=_int(d.get("energy_score")),
            stress_level=_int(d.get("stress_level")), emotions=d.get("emotions"),
            preoccupation=d.get("preoccupation"), note=d.get("note"),
        ))
        saved.append("mood")

    if extracted.get("stress"):
        d = extracted["stress"]
        session.add(Stress(
            checkin_id=cid, date=on_date,
            stress_level=_int(d.get("stress_level")), stressors=d.get("stressors"),
            body_signals=d.get("body_signals"), felt_capacity=_int(d.get("felt_capacity")),
            notes=d.get("notes"),
        ))
        saved.append("stress")

    for i, d in enumerate(_as_list(extracted.get("medication")), start=1):
        existing = session.query(Medication).filter_by(date=on_date).count()
        session.add(Medication(
            checkin_id=cid, date=on_date,
            substance=d.get("substance") or "Elvanse",
            dose_mg=_float(d.get("dose_mg")), taken_at=d.get("taken_at"),
            intake_order=existing + 1,
            perceived_onset=d.get("perceived_onset"),
            perceived_wear_off=d.get("perceived_wear_off"),
            subjective_effect=_int(d.get("subjective_effect")), notes=d.get("notes"),
        ))
        if "medication" not in saved:
            saved.append("medication")

    if extracted.get("sleep"):
        d = extracted["sleep"]
        session.add(Sleep(
            checkin_id=cid, date=on_date,
            hours=_float(d.get("hours")), quality=_int(d.get("quality")), notes=d.get("notes"),
        ))
        saved.append("sleep")

    if extracted.get("cycle"):
        d = extracted["cycle"]
        if d.get("period_started_today"):
            set_cycle_start(session, on_date)
        if d.get("symptoms") or d.get("endometriosis_flare"):
            from app.services.cycle import cycle_info
            info = cycle_info(session, on_date) or {}
            session.add(Cycle(
                date=on_date, cycle_day=info.get("cycle_day"), phase=info.get("phase"),
                symptoms=d.get("symptoms"),
                endometriosis_flare=bool(d.get("endometriosis_flare")),
                flare_level=_int(d.get("flare_level")),
            ))
        saved.append("cycle")

    if extracted.get("body"):
        d = extracted["body"]
        session.add(Body(
            checkin_id=cid, date=on_date,
            weight_kg=_float(d.get("weight_kg")), steps=_int(d.get("steps")),
            physical_activity=d.get("physical_activity"),
        ))
        saved.append("body")

    if extracted.get("nutrition"):
        d = extracted["nutrition"]
        session.add(Nutrition(
            checkin_id=cid, date=on_date,
            flags=d.get("flags"), meal_timing=d.get("meal_timing"), notes=d.get("notes"),
        ))
        saved.append("nutrition")

    for d in _as_list(extracted.get("relationships")):
        session.add(Relationship(
            checkin_id=cid, date=on_date,
            person=d.get("person"), interaction_type=d.get("interaction_type"),
            intensity=_int(d.get("intensity")),
            is_conflict=bool(d.get("is_conflict")), notes=d.get("notes"),
        ))
        if "relationships" not in saved:
            saved.append("relationships")

    if extracted.get("social"):
        d = extracted["social"]
        session.add(Social(
            checkin_id=cid, date=on_date,
            met_people=d.get("met_people"), contact_type=d.get("contact_type"),
            social_energy=_int(d.get("social_energy")),
            alone_time_hours=_float(d.get("alone_time_hours")),
            felt_isolated=d.get("felt_isolated"), notes=d.get("notes"),
        ))
        saved.append("social")

    if extracted.get("faith"):
        d = extracted["faith"]
        session.add(Faith(
            checkin_id=cid, date=on_date,
            practice=d.get("practice"), duration_min=_int(d.get("duration_min")),
            closeness_felt=_int(d.get("closeness_felt")), notes=d.get("notes"),
        ))
        saved.append("faith")

    for d in _as_list(extracted.get("projects")):
        session.add(Project(
            checkin_id=cid, date=on_date,
            project_name=d.get("project_name"), progress_note=d.get("progress_note"),
            worked_today=d.get("worked_today"), blocker=d.get("blocker"),
        ))
        if "projects" not in saved:
            saved.append("projects")

    for d in _as_list(extracted.get("beliefs")):
        if not (d.get("statement") or "").strip():
            continue
        session.add(Belief(
            checkin_id=cid, date=on_date,
            statement=d["statement"].strip(), polarity=d.get("polarity"),
            theme=d.get("theme"), quote=d.get("quote"),
        ))
        if "beliefs" not in saved:
            saved.append("beliefs")

    for d in _as_list(extracted.get("habits")):
        habit = _match_habit(session, d.get("name"))
        if habit is None:
            continue  # only explicitly tracked habits are logged
        existing = session.query(HabitLog).filter_by(habit_id=habit.id, date=on_date).first()
        row = existing or HabitLog(habit_id=habit.id, checkin_id=cid, date=on_date)
        row.done = bool(d.get("done"))
        if d.get("skip_reason"):
            row.skip_reason = d["skip_reason"]
            row.barrier_category = d.get("barrier_category")
        if existing is None:
            session.add(row)
        if "habits" not in saved:
            saved.append("habits")

    return saved


def _match_habit(session, name: str | None):
    """Match an extracted habit name against tracked habits (case-insensitive,
    substring-tolerant so 'Sport' matches 'Sport machen')."""
    if not name:
        return None
    needle = name.strip().lower()
    for habit in session.query(Habit).filter_by(active=True).all():
        h = habit.name.lower()
        if needle == h or needle in h or h in needle:
            return habit
    return None


# ── small coercion helpers (LLMs sometimes return "6" or 6.0 for ints) ──────

def _int(v):
    try:
        return int(round(float(v))) if v is not None else None
    except (TypeError, ValueError):
        return None


def _float(v):
    try:
        return float(v) if v is not None else None
    except (TypeError, ValueError):
        return None


def _as_list(v) -> list:
    if v is None:
        return []
    return v if isinstance(v, list) else [v]
