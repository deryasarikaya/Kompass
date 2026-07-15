"""Knowledge import (§12): extraction is mocked; dedup logic is under test."""
from app.models import Knowledge
from app.services import knowledge_sync


def _fake_llm(entries):
    def fake(system, user):
        return {"entries": entries}
    return fake


def test_import_adds_new_entries(session, monkeypatch):
    monkeypatch.setattr(knowledge_sync.llm, "chat_json", _fake_llm([
        {"category": "Projekt", "content": "Derya baut die AI Start Map als Portfolio-Projekt.",
         "original_date": "2026-06-01"},
        {"category": "Wert", "content": "Deryas Glaube ist zentral für ihre Selbstregulation.",
         "original_date": None},
    ]))
    result = knowledge_sync.import_text(session, "irrelevant paste", source="chatgpt")
    session.flush()
    assert result == {"added": 2, "skipped": 0}
    assert session.query(Knowledge).count() == 2


def test_reimport_is_fully_deduplicated(session, monkeypatch):
    entries = [{"category": "Projekt", "content": "Derya arbeitet an Kompass.", "original_date": None}]
    monkeypatch.setattr(knowledge_sync.llm, "chat_json", _fake_llm(entries))

    knowledge_sync.import_text(session, "paste 1", source="chatgpt")
    session.flush()
    result = knowledge_sync.import_text(session, "paste 2", source="claude")
    session.flush()

    assert result == {"added": 0, "skipped": 1}
    assert session.query(Knowledge).count() == 1


def test_near_duplicate_caught_by_fuzzy_match(session, monkeypatch):
    monkeypatch.setattr(knowledge_sync.llm, "chat_json", _fake_llm(
        [{"category": "Projekt", "content": "Derya arbeitet gerade an dem Projekt Kompass.", "original_date": None}]
    ))
    knowledge_sync.import_text(session, "a", source="chatgpt")
    session.flush()

    monkeypatch.setattr(knowledge_sync.llm, "chat_json", _fake_llm(
        [{"category": "Projekt", "content": "Derya arbeitet gerade an dem Projekt Kompass!", "original_date": None}]
    ))
    result = knowledge_sync.import_text(session, "b", source="claude")
    assert result["added"] == 0
