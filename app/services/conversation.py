"""Conversation mode (§12b): free thinking-partner dialogue with full context.

Unlike a fresh ChatGPT/Claude chat, Kompass answers with Derya's full state:
cycle, sleep, stress, open topics and the knowledge base. After answering, it
silently extracts durable new facts into the `knowledge` table.
"""
import logging

from app.services import llm
from app.services.context import context_as_text
from app.services.persona import build_system_prompt

log = logging.getLogger(__name__)

CONVERSATION_TASK = """AUFGABE: Das ist KEIN strukturierter Check-in, sondern ein freies
Gespräch — Derya denkt laut über etwas nach. Sei ihr Denk- und Reflexionspartner:
- Hör zu, ordne, spiegle. Stelle höchstens eine gute Frage zurück.
- Nutze deinen Kontext aktiv: stelle Bezüge her zu Zyklusphase, Schlaf, Stress,
  bekannten Themen ("Das klingt nach dem Muster, das bei dir oft ... auftritt").
- Verweise, wo es passt, auf echte Menschen und Unterstützung in ihrem Leben.
- Kein "lass uns weiterreden"-Drängen, keine künstliche Bindung. Hilf ihr, das
  Thema zu sortieren, und lass sie dann los.
- Länge: WhatsApp-tauglich, also fokussiert (max. ~8 Sätze).

KONTEXT (inkl. Wissensbasis):
{context}"""


def converse(session, transcript: str, ctx: dict) -> str:
    task = CONVERSATION_TASK.format(context=context_as_text(ctx, include_knowledge=True))
    system = build_system_prompt(session, task)
    reply = llm.chat(system, transcript, temperature=0.7)

    # Silently harvest durable facts from the conversation (best-effort).
    try:
        from app.services.knowledge_sync import import_text
        import_text(session, transcript, source="kompass-gespräch", quiet=True)
    except Exception:
        log.exception("knowledge harvest from conversation failed (non-fatal)")

    return reply
