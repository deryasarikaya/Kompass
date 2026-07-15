"""Zusammenhänge — das Herzstück visuell: Was tut dir gut, was zieht dich
runter, wie hängen Zyklus, Schlaf, Menschen und Energie zusammen.

Method: condition-based mean comparison (same as the correlation engine) —
"on days with X, your mood/energy averaged Δ points different". Fully
explainable, and factors with too little data are shown as "zu wenig Daten"
instead of a fake number (honesty rule).
"""
from datetime import timedelta

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from webapp_pages.shared import (
    C_ENERGIE, C_NEGATIV, C_POSITIV, C_STIMMUNG, INK_MUTED,
    base_layout, daily_mean, load_frames, load_phases, range_picker,
)

MIN_GROUP = 3  # a factor needs ≥3 days on each side before we show a delta

st.title("🔍 Zusammenhänge")
st.caption("Was beeinflusst was? Alles hier ist aus deinen eigenen Tagen berechnet — "
           "je mehr Wochen Daten, desto belastbarer.")

days = range_picker("zusammen_range")
data = load_frames(days)
moods = data["moods"]

if moods.empty or len(moods) < 5:
    st.info("Für Zusammenhänge brauche ich ein paar Wochen Daten. "
            "Ich rechne, sobald genug da ist — kein künstliches Muster vorher.")
    st.stop()

mood_s = daily_mean(moods, "mood_score")
energy_s = daily_mean(moods, "energy_score")

# ── factor days ──────────────────────────────────────────────────────────────

def factor_days() -> dict[str, set]:
    body = data["body"]
    sleep = data["sleep"]
    factors: dict[str, set] = {}

    if not body.empty:
        factors["Bewegung"] = {
            r["date"] for _, r in body.iterrows() if r["physical_activity"]
        }
    if not sleep.empty:
        good = sleep.dropna(subset=["hours"])
        factors["Schlaf ≥ 7h"] = set(good[good["hours"] >= 7]["date"])
        factors["Schlaf < 6h"] = set(good[good["hours"] < 6]["date"])
    faith = data["faith"]
    if not faith.empty:
        factors["Glaubenspraxis"] = set(faith["date"])
    social = data["social"]
    if not social.empty:
        factors["Echter Kontakt"] = set(social[social["met_people"] == True]["date"])  # noqa: E712
    rel = data["relationships"]
    if not rel.empty:
        factors["Konflikt-Tage"] = set(rel[rel["is_conflict"] == True]["date"])  # noqa: E712
    phases = load_phases(days)
    if not phases.empty:
        factors["Luteale Phase"] = set(phases[phases["phase"] == "luteal"]["date"])
    ext = data["external"]
    if not ext.empty:
        drops = ext.dropna(subset=["pressure_change"])
        factors["Luftdruckabfall"] = set(drops[drops["pressure_change"] <= -3]["date"])
    habits = data["habits"]
    if not habits.empty:
        for habit_name, group in habits.groupby("habit"):
            factors[f"„{habit_name}“ gemacht"] = set(group[group["done"] == True]["date"])  # noqa: E712
    return factors


def deltas_for(target: pd.Series) -> pd.DataFrame:
    rows = []
    all_days = set(target.index)
    for name, fdays in factor_days().items():
        with_f = [target[d] for d in all_days & fdays]
        without = [target[d] for d in all_days - fdays]
        if len(with_f) >= MIN_GROUP and len(without) >= MIN_GROUP:
            delta = sum(with_f) / len(with_f) - sum(without) / len(without)
            rows.append({"Faktor": name, "delta": round(delta, 2),
                         "days": len(with_f)})
    return pd.DataFrame(rows).sort_values("delta") if rows else pd.DataFrame()


target_label = st.radio("Wirkung auf", ["Zufriedenheit", "Energie"], horizontal=True)
target = mood_s if target_label == "Zufriedenheit" else energy_s

st.subheader(f"Was hebt und was senkt deine {target_label}?")
deltas = deltas_for(target)
if deltas.empty:
    st.caption("Noch zu wenig überlappende Daten pro Faktor (mind. 3 Tage mit und ohne). "
               "Ich zeige lieber nichts als Scheinsicherheit.")
else:
    fig = go.Figure(go.Bar(
        y=deltas["Faktor"], x=deltas["delta"], orientation="h",
        marker=dict(
            color=[C_POSITIV if v >= 0 else C_NEGATIV for v in deltas["delta"]],
            cornerradius=4,
        ),
        customdata=deltas["days"],
        hovertemplate="%{x:+.1f} Punkte (an %{customdata} Tagen)<extra></extra>",
    ))
    fig.add_vline(x=0, line_color=INK_MUTED, line_width=1)
    fig.update_layout(xaxis_title=f"Δ {target_label} (Punkte auf der 1–10-Skala)")
    fig.update_yaxes(gridcolor="rgba(0,0,0,0)")
    fig.update_xaxes(gridcolor="#e1e0d9")
    st.plotly_chart(base_layout(fig, height=max(300, 44 * len(deltas))), use_container_width=True)
    st.caption(f"Lesart: An Tagen mit diesem Faktor lag deine {target_label} im Schnitt "
               "so viele Punkte höher (blau) oder niedriger (rot) als an Tagen ohne.")

# ── Zyklus-Overlay ───────────────────────────────────────────────────────────
st.subheader("Zyklusphasen im Vergleich")
phases = load_phases(days)
if not phases.empty:
    phase_map = dict(zip(phases["date"], phases["phase"]))
    rows = []
    order = ["menstrual", "follicular", "ovulatory", "luteal"]
    for phase in order:
        pdays = {d for d, p in phase_map.items() if p == phase}
        m = [mood_s[d] for d in mood_s.index if d in pdays]
        e = [energy_s[d] for d in energy_s.index if d in pdays]
        if len(m) >= 2:
            rows.append({"Phase": phase, "Zufriedenheit": sum(m) / len(m),
                         "Energie": sum(e) / len(e) if e else None, "Tage": len(m)})
    if rows:
        pf = pd.DataFrame(rows)
        fig = go.Figure()
        fig.add_trace(go.Bar(x=pf["Phase"], y=pf["Energie"], name="Energie",
                             marker=dict(color=C_ENERGIE, cornerradius=4)))
        fig.add_trace(go.Bar(x=pf["Phase"], y=pf["Zufriedenheit"], name="Zufriedenheit",
                             marker=dict(color=C_STIMMUNG, cornerradius=4)))
        fig.update_layout(barmode="group")
        st.plotly_chart(base_layout(fig, ymax=10.5), use_container_width=True)
    else:
        st.caption("Noch nicht genug Tage pro Phase.")
else:
    st.caption("Kein Zyklusstart konfiguriert (WhatsApp: „zyklusstart“ am Tag 1 senden).")

# ── Schlaf → Folgetag ────────────────────────────────────────────────────────
st.subheader("Schlaf → Energie am Folgetag")
sleep_s = daily_mean(data["sleep"], "hours")
if not sleep_s.empty and not energy_s.empty:
    pairs = []
    for d, hours in sleep_s.items():
        next_day = d + timedelta(days=1)
        if next_day in energy_s.index:
            pairs.append({"Schlaf (h)": hours, "Energie am Folgetag": energy_s[next_day]})
    if len(pairs) >= 5:
        pf = pd.DataFrame(pairs)
        fig = go.Figure(go.Scatter(
            x=pf["Schlaf (h)"], y=pf["Energie am Folgetag"], mode="markers",
            marker=dict(size=10, color=C_ENERGIE, opacity=0.75,
                        line=dict(color="#fcfcfb", width=2)),
            hovertemplate="%{x:.1f}h → Energie %{y:.0f}/10<extra></extra>",
        ))
        fig.update_layout(xaxis_title="Schlafstunden", yaxis_title="Energie am Folgetag",
                          hovermode="closest")
        fig.update_xaxes(showgrid=True, gridcolor="#e1e0d9")
        st.plotly_chart(base_layout(fig, ymax=10.5), use_container_width=True)
    else:
        st.caption("Noch zu wenige Schlaf-Energie-Paare — kommt mit der Zeit.")
else:
    st.caption("Dafür brauche ich Schlaf- und Energie-Daten.")

# ── gespeicherte Muster ──────────────────────────────────────────────────────
st.subheader("Erkannte Muster (Korrelations-Engine)")
if st.button("🔄 Analyse jetzt ausführen"):
    from app.db import session_scope
    from app.services.correlations import run_analysis
    with st.spinner("Ich rechne..."):
        with session_scope() as session:
            findings = run_analysis(session, persist=True)
    st.cache_data.clear()
    if findings:
        st.success(f"{len(findings)} Muster gefunden.")
    else:
        st.info("Zu früh für belastbare Muster — ich beobachte weiter.")
    st.rerun()

insights = data["insights"]
if not insights.empty:
    for _, row in insights.iterrows():
        st.markdown(f"🔍 {row['content']}  \n"
                    f"<span style='color:{INK_MUTED};font-size:0.85em'>"
                    f"{pd.to_datetime(row['created_at']).strftime('%d.%m.%Y')}"
                    f" · Konfidenz: {row['confidence'] or '–'}</span>",
                    unsafe_allow_html=True)
else:
    st.caption("Noch keine gespeicherten Muster.")
