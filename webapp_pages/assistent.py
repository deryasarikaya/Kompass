"""Assistent & Berichte — alles, was Kompass sonst per WhatsApp-Befehl kann:
Wochenreport, Elvanse-Spiegel, Standort, Gewohnheiten, Persona, Wissens-Import.
"""
import streamlit as st

from app.db import session_scope
from app.services.assistant import status_overview
from app.services.habits import add_habit, list_habits, remove_habit
from app.services.knowledge_sync import import_text
from app.services.persona import PRESETS, get_persona_text, set_persona
from app.services.reports import weekly_report
from app.services.similar_days import mirror_message

st.title("🧭 Assistent & Berichte")

# ── Berichte ─────────────────────────────────────────────────────────────────
st.subheader("Auf Anfrage")
c1, c2, c3 = st.columns(3)

if c1.button("📊 Wochenreport", use_container_width=True):
    with st.spinner("Ich stelle deine Woche zusammen..."):
        with session_scope() as session:
            st.session_state["assistent_output"] = weekly_report(session)
    st.cache_data.clear()

if c2.button("💊 Elvanse-Spiegel", use_container_width=True,
             help="Ähnliche Tage aus deiner eigenen Historie — rein rückblickend."):
    with session_scope() as session:
        st.session_state["assistent_output"] = mirror_message(session)

if c3.button("📍 Wo stehe ich?", use_container_width=True):
    with session_scope() as session:
        st.session_state["assistent_output"] = status_overview(session)

if st.session_state.get("assistent_output"):
    st.markdown("---")
    st.text(st.session_state["assistent_output"])

st.divider()

# ── Gewohnheiten ─────────────────────────────────────────────────────────────
st.subheader("Gewohnheiten verwalten")
with session_scope() as session:
    st.text(list_habits(session))

hc1, hc2 = st.columns(2)
with hc1:
    new_name = st.text_input("Neue Gewohnheit", placeholder="z.B. Abendspaziergang")
    if st.button("Anlegen") and new_name:
        with session_scope() as session:
            message = add_habit(session, new_name)
        st.cache_data.clear()
        st.success(message)
        st.rerun()
with hc2:
    del_name = st.text_input("Gewohnheit beenden", placeholder="Name")
    if st.button("Nicht mehr tracken") and del_name:
        with session_scope() as session:
            message = remove_habit(session, del_name)
        st.cache_data.clear()
        st.info(message)
        st.rerun()

st.divider()

# ── Persona ──────────────────────────────────────────────────────────────────
st.subheader("Kompass' Charakter")
with session_scope() as session:
    current = get_persona_text(session)

labels = {"direkt": "Direkt & ehrlich", "warm": "Warm & sanft",
          "coach": "Coach", "nuechtern": "Nüchtern & sachlich"}
choice = st.radio(
    "Stil", list(PRESETS) + ["custom"],
    format_func=lambda p: labels.get(p, "Eigener Text"),
    horizontal=True,
)
if choice == "custom":
    custom_text = st.text_area("Dein eigener Charakter-Text", value="", height=120,
                               placeholder="Beschreib, wie Kompass mit dir sprechen soll...")
    if st.button("Übernehmen") and custom_text.strip():
        with session_scope() as session:
            message = set_persona(session, custom_prompt=custom_text.strip())
        st.success(message)
else:
    if st.button("Stil aktivieren"):
        with session_scope() as session:
            message = set_persona(session, preset=choice)
        st.success(message)

with st.expander("Aktueller Persona-Text"):
    st.write(current)
    st.caption("Die Grundregeln (keine Dosis-Empfehlungen, keine Schuld-Sprache, kein "
               "Katastrophisieren …) liegen unter jeder Persona und sind nicht änderbar.")

st.divider()

# ── Wissens-Import ───────────────────────────────────────────────────────────
st.subheader("Wissens-Import")
st.caption("Kopiere dein ChatGPT- oder Claude-Memory hier rein — Kompass übernimmt nur, "
           "was neu ist (Dedup läuft automatisch).")
source = st.radio("Quelle", ["chatgpt", "claude"], horizontal=True)
paste = st.text_area("Memory-Text", height=160)
if st.button("Importieren") and paste.strip():
    with st.spinner("Ich lese und sortiere..."):
        with session_scope() as session:
            result = import_text(session, paste, source=source)
    st.cache_data.clear()
    st.success(f"{result['added']} neue Einträge übernommen, {result['skipped']} kannte ich schon.")
