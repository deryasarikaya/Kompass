"""Check-in reply generation (§8): acknowledge what was logged, ask at most
1-2 targeted follow-up questions about what is missing or notable.
"""
import json

from app.services import llm
from app.services.context import context_as_text
from app.services.persona import build_system_prompt

REPLY_TASK = """AUFGABE: Derya hat gerade einen Check-in per Sprachnachricht geschickt.
Du bekommst ihren Transkript-Text, den Kontext und was die Extraktion gespeichert hat.

Schreib eine kurze WhatsApp-Antwort (max. ~4 Sätze):
1. Bestätige knapp und menschlich, was du mitgenommen hast (nicht als Liste, sondern natürlich).
2. Wenn 'missing_domains' oder 'followup_suggestion' etwas Sinnvolles enthält: stelle
   MAXIMAL 1-2 gezielte Rückfragen. Wenn nichts Wichtiges fehlt: keine Rückfrage erzwingen.
   Sonderfall: Wurde eine getrackte Gewohnheit ausgelassen OHNE genannten Grund, ist die
   sanfte Warum-Frage die wichtigste Rückfrage ("Was hat dich abgehalten — zu müde, keine
   Zeit, keine Lust?"). Neugierig fragen, nie vorwurfsvoll — der Grund ist der Datenpunkt.
3. Wenn etwas im Transkript auffällig ist (sehr niedrige Werte, harter Tag), geh kurz
   und warm darauf ein — ohne Drama.

KONTEXT:
{context}

GESPEICHERT: {saved}
EXTRAKTION: {extracted}"""


def generate_reply(session, transcript: str, extracted: dict, saved: list[str], ctx: dict) -> str:
    task = REPLY_TASK.format(
        context=context_as_text(ctx),
        saved=", ".join(saved) or "nichts (keine strukturierten Daten erkannt)",
        extracted=json.dumps(
            {k: v for k, v in extracted.items() if k not in ("mode",)},
            ensure_ascii=False, default=str,
        )[:2000],
    )
    system = build_system_prompt(session, task)
    return llm.chat(system, transcript, temperature=0.6)
