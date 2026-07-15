"""Data model (§6 of the build brief).

Design notes:
- One row per *domain entry*, keyed by date, so the correlation engine can join
  everything on the calendar day.
- `medication` is one row per intake (not per day) — Elvanse is split over the
  day and the split pattern itself is an analysis target.
- List/dict fields use the portable JSON type (works on PostgreSQL and SQLite).
"""
from datetime import datetime, date as date_type, timezone

from sqlalchemy import (
    Boolean, Date, DateTime, Float, ForeignKey, Integer, String, Text, JSON,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


def _now() -> datetime:
    # stored naive-UTC for cross-DB consistency (SQLite has no tz-aware type)
    return datetime.now(timezone.utc).replace(tzinfo=None)


class Checkin(Base):
    """Raw entry per voice message (or text message)."""
    __tablename__ = "checkins"

    id: Mapped[int] = mapped_column(primary_key=True)
    timestamp: Mapped[datetime] = mapped_column(DateTime, default=_now)
    raw_transcript: Mapped[str] = mapped_column(Text)
    audio_duration_sec: Mapped[float | None] = mapped_column(Float)
    type: Mapped[str] = mapped_column(String(20), default="spontaneous")  # morning/evening/spontaneous/conversation


class Mood(Base):
    __tablename__ = "mood"

    id: Mapped[int] = mapped_column(primary_key=True)
    checkin_id: Mapped[int | None] = mapped_column(ForeignKey("checkins.id"))
    date: Mapped[date_type] = mapped_column(Date, index=True)
    mood_score: Mapped[int | None] = mapped_column(Integer)      # 1-10
    energy_score: Mapped[int | None] = mapped_column(Integer)    # 1-10
    stress_level: Mapped[int | None] = mapped_column(Integer)    # 1-10
    emotions: Mapped[list | None] = mapped_column(JSON)          # granular: ängstlich, hyperfokussiert, ...
    preoccupation: Mapped[str | None] = mapped_column(Text)      # mental load right now
    note: Mapped[str | None] = mapped_column(Text)


class Stress(Base):
    """Own dimension — stress↔mood↔cycle↔sleep is a core analysis target."""
    __tablename__ = "stress"

    id: Mapped[int] = mapped_column(primary_key=True)
    checkin_id: Mapped[int | None] = mapped_column(ForeignKey("checkins.id"))
    date: Mapped[date_type] = mapped_column(Date, index=True)
    stress_level: Mapped[int | None] = mapped_column(Integer)    # 1-10
    stressors: Mapped[list | None] = mapped_column(JSON)         # Behörde, Co-Parenting, Finanzen, ...
    body_signals: Mapped[list | None] = mapped_column(JSON)      # Anspannung, Zähneknirschen, ...
    felt_capacity: Mapped[int | None] = mapped_column(Integer)   # 1-10
    notes: Mapped[str | None] = mapped_column(Text)


class Medication(Base):
    """One row PER INTAKE. Daily total + split pattern are derived, not stored."""
    __tablename__ = "medication"

    id: Mapped[int] = mapped_column(primary_key=True)
    checkin_id: Mapped[int | None] = mapped_column(ForeignKey("checkins.id"))
    date: Mapped[date_type] = mapped_column(Date, index=True)
    substance: Mapped[str] = mapped_column(String(50), default="Elvanse")
    dose_mg: Mapped[float | None] = mapped_column(Float)
    taken_at: Mapped[str | None] = mapped_column(String(5))      # "HH:MM"
    intake_order: Mapped[int | None] = mapped_column(Integer)    # 1st/2nd/3rd intake of the day
    perceived_onset: Mapped[str | None] = mapped_column(String(50))
    perceived_wear_off: Mapped[str | None] = mapped_column(String(50))
    subjective_effect: Mapped[int | None] = mapped_column(Integer)  # 1-10
    notes: Mapped[str | None] = mapped_column(Text)


class Cycle(Base):
    __tablename__ = "cycle"

    id: Mapped[int] = mapped_column(primary_key=True)
    date: Mapped[date_type] = mapped_column(Date, index=True)
    cycle_day: Mapped[int | None] = mapped_column(Integer)
    phase: Mapped[str | None] = mapped_column(String(20))        # menstrual/follicular/ovulatory/luteal
    symptoms: Mapped[list | None] = mapped_column(JSON)
    endometriosis_flare: Mapped[bool | None] = mapped_column(Boolean)
    flare_level: Mapped[int | None] = mapped_column(Integer)     # 1-10 if flare


class Sleep(Base):
    __tablename__ = "sleep"

    id: Mapped[int] = mapped_column(primary_key=True)
    checkin_id: Mapped[int | None] = mapped_column(ForeignKey("checkins.id"))
    date: Mapped[date_type] = mapped_column(Date, index=True)
    hours: Mapped[float | None] = mapped_column(Float)
    quality: Mapped[int | None] = mapped_column(Integer)         # 1-10
    notes: Mapped[str | None] = mapped_column(Text)


class Body(Base):
    __tablename__ = "body"

    id: Mapped[int] = mapped_column(primary_key=True)
    checkin_id: Mapped[int | None] = mapped_column(ForeignKey("checkins.id"))
    date: Mapped[date_type] = mapped_column(Date, index=True)
    weight_kg: Mapped[float | None] = mapped_column(Float)       # correlation data only, never coached (§9b.7)
    steps: Mapped[int | None] = mapped_column(Integer)
    physical_activity: Mapped[list | None] = mapped_column(JSON)  # [{type, duration_min, intensity}]


class Nutrition(Base):
    """No calorie counting, no diet goals — only factors that may move mood/sleep/focus."""
    __tablename__ = "nutrition"

    id: Mapped[int] = mapped_column(primary_key=True)
    checkin_id: Mapped[int | None] = mapped_column(ForeignKey("checkins.id"))
    date: Mapped[date_type] = mapped_column(Date, index=True)
    flags: Mapped[dict | None] = mapped_column(JSON)             # {caffeine, sugar, alcohol}
    meal_timing: Mapped[str | None] = mapped_column(String(100))
    notes: Mapped[str | None] = mapped_column(Text)


class Relationship(Base):
    """Single interactions (a conflict, a nice call, ...)."""
    __tablename__ = "relationships"

    id: Mapped[int] = mapped_column(primary_key=True)
    checkin_id: Mapped[int | None] = mapped_column(ForeignKey("checkins.id"))
    date: Mapped[date_type] = mapped_column(Date, index=True)
    person: Mapped[str | None] = mapped_column(String(100))
    interaction_type: Mapped[str | None] = mapped_column(String(20))  # Konflikt/positiv/neutral
    intensity: Mapped[int | None] = mapped_column(Integer)       # 1-10
    is_conflict: Mapped[bool] = mapped_column(Boolean, default=False)
    notes: Mapped[str | None] = mapped_column(Text)


class Social(Base):
    """Daily social balance — separate from single interactions, for isolation patterns."""
    __tablename__ = "social"

    id: Mapped[int] = mapped_column(primary_key=True)
    checkin_id: Mapped[int | None] = mapped_column(ForeignKey("checkins.id"))
    date: Mapped[date_type] = mapped_column(Date, index=True)
    met_people: Mapped[bool | None] = mapped_column(Boolean)
    contact_type: Mapped[list | None] = mapped_column(JSON)      # persönlich/Anruf/Nachricht/niemand
    social_energy: Mapped[int | None] = mapped_column(Integer)   # 1-10, how connecting it felt
    alone_time_hours: Mapped[float | None] = mapped_column(Float)
    felt_isolated: Mapped[bool | None] = mapped_column(Boolean)
    notes: Mapped[str | None] = mapped_column(Text)


class Faith(Base):
    __tablename__ = "faith"

    id: Mapped[int] = mapped_column(primary_key=True)
    checkin_id: Mapped[int | None] = mapped_column(ForeignKey("checkins.id"))
    date: Mapped[date_type] = mapped_column(Date, index=True)
    practice: Mapped[str | None] = mapped_column(String(50))     # Gebet/Bibel/Stille/Gemeinschaft
    duration_min: Mapped[int | None] = mapped_column(Integer)
    closeness_felt: Mapped[int | None] = mapped_column(Integer)  # 1-10
    notes: Mapped[str | None] = mapped_column(Text)


class Project(Base):
    __tablename__ = "projects"

    id: Mapped[int] = mapped_column(primary_key=True)
    checkin_id: Mapped[int | None] = mapped_column(ForeignKey("checkins.id"))
    date: Mapped[date_type] = mapped_column(Date, index=True)
    project_name: Mapped[str | None] = mapped_column(String(100))
    progress_note: Mapped[str | None] = mapped_column(Text)
    worked_today: Mapped[bool | None] = mapped_column(Boolean)
    blocker: Mapped[str | None] = mapped_column(Text)


class ExternalContext(Base):
    """Auto-filled context (weather, calendar) — never entered by the user."""
    __tablename__ = "external_context"

    id: Mapped[int] = mapped_column(primary_key=True)
    date: Mapped[date_type] = mapped_column(Date, index=True, unique=True)
    weather: Mapped[dict | None] = mapped_column(JSON)           # {temp, pressure, condition, ...}
    calendar: Mapped[dict | None] = mapped_column(JSON)          # {event_count, events: [...]}
    pressure_change: Mapped[float | None] = mapped_column(Float)  # hPa vs. previous day (migraine/flare factor)


class Insight(Base):
    """Patterns generated by the correlation engine and proactive assistant."""
    __tablename__ = "insights"

    id: Mapped[int] = mapped_column(primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    type: Mapped[str] = mapped_column(String(30))                # correlation/alert/weekly_summary
    content: Mapped[str] = mapped_column(Text)
    confidence: Mapped[str | None] = mapped_column(String(20))   # low/medium/high
    domains_involved: Mapped[list | None] = mapped_column(JSON)
    acknowledged: Mapped[bool] = mapped_column(Boolean, default=False)


class Knowledge(Base):
    """Knowledge sync from Claude/ChatGPT memory pastes + conversation mode (§12)."""
    __tablename__ = "knowledge"

    id: Mapped[int] = mapped_column(primary_key=True)
    source: Mapped[str] = mapped_column(String(30))              # claude/chatgpt/kompass-gespräch
    extracted_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    category: Mapped[str | None] = mapped_column(String(30))     # Entscheidung/Muster/Projekt/Wert/offenes Thema/Lebensereignis
    content: Mapped[str] = mapped_column(Text)
    original_date: Mapped[date_type | None] = mapped_column(Date)
    dedup_hash: Mapped[str | None] = mapped_column(String(64), index=True)


class Belief(Base):
    """Glaubenssätze surfaced in check-ins/conversations — psychological pattern
    data, mirrored back over weeks. Reflection material, never a diagnosis."""
    __tablename__ = "beliefs"

    id: Mapped[int] = mapped_column(primary_key=True)
    checkin_id: Mapped[int | None] = mapped_column(ForeignKey("checkins.id"))
    date: Mapped[date_type] = mapped_column(Date, index=True)
    statement: Mapped[str] = mapped_column(Text)                 # the belief, paraphrased ("Ich muss alles allein schaffen")
    polarity: Mapped[str | None] = mapped_column(String(20))     # hinderlich / stärkend / neutral
    theme: Mapped[str | None] = mapped_column(String(50))        # Selbstwert, Leistung, Kontrolle, Beziehung, ...
    quote: Mapped[str | None] = mapped_column(Text)              # supporting words from the transcript


class Habit(Base):
    """A habit Derya chose to track (created explicitly via WhatsApp command)."""
    __tablename__ = "habits"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100), unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    active: Mapped[bool] = mapped_column(Boolean, default=True)


class HabitLog(Base):
    """One row per habit per day it was mentioned. skip_reason is the answer to
    the gentle 'why?' — the raw material for barrier analysis."""
    __tablename__ = "habit_log"

    id: Mapped[int] = mapped_column(primary_key=True)
    habit_id: Mapped[int] = mapped_column(ForeignKey("habits.id"), index=True)
    checkin_id: Mapped[int | None] = mapped_column(ForeignKey("checkins.id"))
    date: Mapped[date_type] = mapped_column(Date, index=True)
    done: Mapped[bool] = mapped_column(Boolean, default=False)
    skip_reason: Mapped[str | None] = mapped_column(Text)        # "war zu müde"
    barrier_category: Mapped[str | None] = mapped_column(String(30))  # Müdigkeit/Zeit/Überforderung/Motivation/Sonstiges


class Setting(Base):
    """Key/value configuration, e.g. persona_prompt, persona_preset, cycle_start_date."""
    __tablename__ = "settings"

    id: Mapped[int] = mapped_column(primary_key=True)
    key: Mapped[str] = mapped_column(String(100), unique=True, index=True)
    value: Mapped[str | None] = mapped_column(Text)


# ── settings helpers ─────────────────────────────────────────────────────────

def get_setting(session, key: str, default: str | None = None) -> str | None:
    row = session.query(Setting).filter_by(key=key).first()
    return row.value if row and row.value is not None else default


def set_setting(session, key: str, value: str) -> None:
    row = session.query(Setting).filter_by(key=key).first()
    if row:
        row.value = value
    else:
        session.add(Setting(key=key, value=value))
