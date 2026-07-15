"""Kompass Web — das digitale Therapeutenzimmer.

Eine Oberfläche über derselben Datenbank und Pipeline wie der WhatsApp-Bot:
reinsprechen (Browser-Mikrofon), Tracking sehen, Zusammenhänge verstehen.

Run:  streamlit run webapp.py
Deps: pip install -r requirements-dashboard.txt

Optional: set KOMPASS_WEB_PASSWORD in .env to gate the app when it runs
anywhere but localhost.
"""
import os

import streamlit as st
from dotenv import load_dotenv

load_dotenv()

st.set_page_config(page_title="Kompass", page_icon="🧭", layout="wide")

from app.db import init_db  # noqa: E402  (after set_page_config)

init_db()

password = os.getenv("KOMPASS_WEB_PASSWORD")
if password and not st.session_state.get("auth_ok"):
    st.title("🧭 Kompass")
    entered = st.text_input("Passwort", type="password")
    if entered == password:
        st.session_state["auth_ok"] = True
        st.rerun()
    elif entered:
        st.error("Falsches Passwort.")
    st.stop()

pages = [
    st.Page("webapp_pages/checkin.py", title="Check-in & Gespräch", icon="🎙️", default=True),
    st.Page("webapp_pages/uebersicht.py", title="Übersicht", icon="📊"),
    st.Page("webapp_pages/koerper.py", title="Körper & Elvanse", icon="🌙"),
    st.Page("webapp_pages/zusammenhaenge.py", title="Zusammenhänge", icon="🔍"),
    st.Page("webapp_pages/menschen.py", title="Menschen", icon="👥"),
    st.Page("webapp_pages/assistent.py", title="Assistent & Berichte", icon="🧭"),
]
st.navigation(pages).run()
