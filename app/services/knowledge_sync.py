"""Knowledge sync (§12, level 1): paste ChatGPT/Claude memory text (or harvest
conversation-mode messages), extract structured facts, dedupe, store.

Dedup strategy (diff-import): exact match via SHA-256 over normalized content,
fuzzy match via difflib ratio against recent entries. No embeddings needed at
this scale (a few hundred facts).
"""
import hashlib
import json
import logging
import re
from datetime import date
from difflib import SequenceMatcher

from app.models import Knowledge
from app.services import llm

log = logging.getLogger(__name__)

FUZZY_THRESHOLD = 0.87

KNOWLEDGE_SYSTEM = """Du extrahierst aus einem Text dauerhafte, relevante Fakten über Derya
für ihre persönliche Wissensbasis. Quelle ist ein Memory-Export aus ChatGPT/Claude oder ein
Gesprächs-Transkript.

Antworte NUR mit JSON:
{"entries": [{"category": "Entscheidung|Muster|Projekt|Wert|offenes Thema|Lebensereignis",
              "content": "kompakter Fakt in einem Satz, dritte Person (Derya ...)",
              "original_date": "YYYY-MM-DD oder null"}]}

REGELN:
- Nur DAUERHAFT Relevantes (Entscheidungen, laufende Projekte, Werte, offene Themen,
  Lebensereignisse, wiederkehrende Muster). KEINE Tagesbefindlichkeiten, kein Smalltalk.
- Jeder Eintrag eigenständig verständlich, ohne den Quelltext.
- Maximal 20 Einträge, die wichtigsten zuerst. Leeres Array, wenn nichts Dauerhaftes drin ist."""


def _normalize(text: str) -> str:
    return re.sub(r"\W+", " ", text.lower()).strip()


def _hash(text: str) -> str:
    return hashlib.sha256(_normalize(text).encode()).hexdigest()


def _is_duplicate(session, content: str, dedup_hash: str) -> bool:
    if session.query(Knowledge).filter_by(dedup_hash=dedup_hash).first():
        return True
    norm = _normalize(content)
    recent = session.query(Knowledge).order_by(Knowledge.extracted_at.desc()).limit(300).all()
    return any(
        SequenceMatcher(None, norm, _normalize(k.content)).ratio() >= FUZZY_THRESHOLD
        for k in recent
    )


def import_text(session, text: str, source: str, quiet: bool = False) -> dict:
    """Extract + dedupe + store. Returns {'added': n, 'skipped': n}."""
    result = llm.chat_json(KNOWLEDGE_SYSTEM, text[:15000])
    entries = result.get("entries", []) if isinstance(result, dict) else []

    added = skipped = 0
    for entry in entries:
        content = (entry.get("content") or "").strip()
        if not content:
            continue
        h = _hash(content)
        if _is_duplicate(session, content, h):
            skipped += 1
            continue
        original = None
        if entry.get("original_date"):
            try:
                original = date.fromisoformat(str(entry["original_date"])[:10])
            except ValueError:
                pass
        session.add(Knowledge(
            source=source, category=entry.get("category"),
            content=content, original_date=original, dedup_hash=h,
        ))
        added += 1

    if not quiet:
        log.info("Knowledge import from %s: %d added, %d duplicates skipped", source, added, skipped)
    return {"added": added, "skipped": skipped}
