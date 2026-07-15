"""Extraction persistence: structured JSON → domain tables (§8)."""
from datetime import date

from app.models import (
    Checkin, Faith, Medication, Mood, Relationship, Sleep, get_setting,
)
from app.services.extraction import persist, _int, _float

SAMPLE = {
    "mode": "checkin",
    "mood": {"mood_score": 6, "energy_score": 4, "emotions": ["überfordert", "zufrieden"]},
    "medication": [
        {"dose_mg": 20, "taken_at": "08:00", "subjective_effect": 7},
        {"dose_mg": 20, "taken_at": "14:00"},
    ],
    "sleep": {"hours": 6.5, "quality": 5},
    "relationships": [{"person": "Andrés", "is_conflict": True, "intensity": 6,
                       "interaction_type": "Konflikt", "notes": "Diskussion wegen Übergabe"}],
    "faith": {"practice": "Gebet", "closeness_felt": 8},
    "missing_domains": ["nutrition"],
}


def _make_checkin(session) -> Checkin:
    checkin = Checkin(raw_transcript="test", type="evening")
    session.add(checkin)
    session.flush()
    return checkin


def test_persist_writes_all_mentioned_domains(session):
    checkin = _make_checkin(session)
    saved = persist(session, SAMPLE, checkin, date(2026, 7, 10))
    session.flush()

    assert set(saved) == {"mood", "medication", "sleep", "relationships", "faith"}
    mood = session.query(Mood).one()
    assert mood.mood_score == 6 and mood.emotions == ["überfordert", "zufrieden"]
    assert session.query(Sleep).one().hours == 6.5
    rel = session.query(Relationship).one()
    assert rel.person == "Andrés" and rel.is_conflict is True
    assert session.query(Faith).one().practice == "Gebet"


def test_medication_one_row_per_intake_with_order(session):
    checkin = _make_checkin(session)
    persist(session, SAMPLE, checkin, date(2026, 7, 10))
    session.flush()

    meds = session.query(Medication).order_by(Medication.intake_order).all()
    assert len(meds) == 2
    assert [m.intake_order for m in meds] == [1, 2]
    assert sum(m.dose_mg for m in meds) == 40
    assert meds[0].taken_at == "08:00"


def test_period_start_updates_cycle_setting(session):
    checkin = _make_checkin(session)
    persist(session, {"cycle": {"period_started_today": True}}, checkin, date(2026, 7, 10))
    session.flush()
    assert get_setting(session, "cycle_start_date") == "2026-07-10"


def test_empty_extraction_saves_nothing(session):
    checkin = _make_checkin(session)
    assert persist(session, {}, checkin, date(2026, 7, 10)) == []


def test_beliefs_are_persisted(session):
    checkin = _make_checkin(session)
    extracted = {"beliefs": [
        {"statement": "Ich muss alles allein schaffen", "polarity": "hinderlich",
         "theme": "Kontrolle", "quote": "ich kann das ja eh niemandem abgeben"},
        {"statement": "", "polarity": "hinderlich"},  # empty → skipped
    ]}
    saved = persist(session, extracted, checkin, date(2026, 7, 10))
    session.flush()

    from app.models import Belief
    assert "beliefs" in saved
    rows = session.query(Belief).all()
    assert len(rows) == 1
    assert rows[0].theme == "Kontrolle"
    assert rows[0].polarity == "hinderlich"


def test_coercion_tolerates_llm_type_noise():
    assert _int("6") == 6
    assert _int(6.7) == 7
    assert _int("viel") is None
    assert _float("6.5") == 6.5
    assert _float(None) is None
