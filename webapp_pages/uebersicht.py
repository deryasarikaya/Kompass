"""Übersicht — Stat-Kacheln, mentale Energie, Schlaf, Produktivität,
Gewohnheiten, Glaubenssätze, aktuelle Muster."""
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from webapp_pages.shared import (
    C_ENERGIE, C_NEGATIV, C_NEUTRAL, C_POSITIV, C_STIMMUNG, C_STRESS, INK_MUTED,
    base_layout, daily_mean, load_frames, range_picker, series_line,
)

st.title("📊 Übersicht")

days = range_picker("uebersicht_range")
data = load_frames(days)
moods = data["moods"]

if moods.empty and data["sleep"].empty:
    st.info("Noch keine Daten im gewählten Zeitraum. Sprich einen Check-in ein — "
            "per WhatsApp oder direkt hier unter „Check-in & Gespräch“.")
    st.stop()

mood_s = daily_mean(moods, "mood_score")
energy_s = daily_mean(moods, "energy_score")
stress_all = pd.concat([
    daily_mean(moods, "stress_level"), daily_mean(data["stress"], "stress_level"),
])
stress_s = stress_all.groupby(stress_all.index).mean() if not stress_all.empty else stress_all
sleep_s = daily_mean(data["sleep"], "hours")

c1, c2, c3, c4 = st.columns(4)
c1.metric("Ø Zufriedenheit", f"{mood_s.mean():.1f}/10" if not mood_s.empty else "–")
c2.metric("Ø Mentale Energie", f"{energy_s.mean():.1f}/10" if not energy_s.empty else "–")
c3.metric("Ø Stress", f"{stress_s.mean():.1f}/10" if not stress_s.empty else "–")
c4.metric("Ø Schlaf", f"{sleep_s.mean():.1f}h" if not sleep_s.empty else "–")

st.subheader("Mentale Energie, Zufriedenheit & Stress")
fig = go.Figure()
series_line(fig, energy_s, "Energie", C_ENERGIE)
series_line(fig, mood_s, "Zufriedenheit", C_STIMMUNG)
series_line(fig, stress_s, "Stress", C_STRESS)
if fig.data:
    st.plotly_chart(base_layout(fig, ymax=10.5), use_container_width=True)
else:
    st.caption("Noch keine Stimmungs-/Energie-Daten.")

left, right = st.columns(2)
with left:
    st.subheader("Schlaf")
    if not sleep_s.empty:
        fig = go.Figure(go.Bar(
            x=sleep_s.index, y=sleep_s.values, name="Stunden",
            marker=dict(color=C_ENERGIE, cornerradius=4),
        ))
        fig.add_hline(y=6, line_dash="dot", line_color=INK_MUTED,
                      annotation_text="6h", annotation_font_color=INK_MUTED)
        st.plotly_chart(base_layout(fig), use_container_width=True)
    else:
        st.caption("Noch keine Schlaf-Daten.")

with right:
    st.subheader("Produktivität (Projekt-Tage pro Woche)")
    projects = data["projects"]
    if not projects.empty and projects["worked_today"].notna().any():
        worked = projects[projects["worked_today"] == True]  # noqa: E712
        per_week = (
            worked.assign(week=pd.to_datetime(worked["date"]).dt.strftime("KW %V"))
            .groupby("week")["date"].nunique()
        )
        fig = go.Figure(go.Bar(
            x=per_week.index, y=per_week.values, name="Projekt-Tage",
            marker=dict(color=C_STIMMUNG, cornerradius=4),
        ))
        st.plotly_chart(base_layout(fig), use_container_width=True)
    else:
        st.caption("Noch keine Projekt-Daten.")

habits = data["habits"]
if not habits.empty:
    st.subheader("Gewohnheiten")
    agg = habits.groupby("habit")["done"].agg(["sum", "count"])
    agg["skipped"] = agg["count"] - agg["sum"]
    fig = go.Figure()
    fig.add_trace(go.Bar(
        y=agg.index, x=agg["sum"], name="gemacht", orientation="h",
        marker=dict(color=C_ENERGIE, cornerradius=4),
    ))
    fig.add_trace(go.Bar(
        y=agg.index, x=agg["skipped"], name="ausgelassen", orientation="h",
        marker=dict(color=C_NEUTRAL, cornerradius=4, line=dict(color=INK_MUTED, width=1)),
    ))
    fig.update_layout(barmode="stack", bargap=0.4)
    st.plotly_chart(base_layout(fig), use_container_width=True)

    barriers = habits.dropna(subset=["barrier"])
    if not barriers.empty:
        counts = barriers["barrier"].value_counts()
        st.caption("Häufigste Auslass-Gründe: " +
                   ", ".join(f"{k} ({v}×)" for k, v in counts.head(3).items()))

beliefs = data["beliefs"]
if not beliefs.empty:
    st.subheader("Glaubenssätze nach Thema")
    themed = beliefs.dropna(subset=["theme"])
    if not themed.empty:
        pivot = themed.groupby(["theme", "polarity"]).size().unstack(fill_value=0)
        fig = go.Figure()
        if "hinderlich" in pivot:
            fig.add_trace(go.Bar(y=pivot.index, x=pivot["hinderlich"], name="hinderlich",
                                 orientation="h", marker=dict(color=C_NEGATIV, cornerradius=4)))
        if "stärkend" in pivot:
            fig.add_trace(go.Bar(y=pivot.index, x=pivot["stärkend"], name="stärkend",
                                 orientation="h", marker=dict(color=C_POSITIV, cornerradius=4)))
        fig.update_layout(barmode="group", bargap=0.3)
        st.plotly_chart(base_layout(fig), use_container_width=True)
    with st.expander("Alle erfassten Glaubenssätze"):
        st.dataframe(beliefs.sort_values("date", ascending=False),
                     use_container_width=True, hide_index=True)

insights = data["insights"]
if not insights.empty:
    st.subheader("Aktuelle Muster & Impulse")
    for _, row in insights.head(8).iterrows():
        icon = "🔍" if row["type"] == "correlation" else "💡"
        st.markdown(f"{icon} {row['content']}  \n"
                    f"<span style='color:{INK_MUTED};font-size:0.85em'>"
                    f"{pd.to_datetime(row['created_at']).strftime('%d.%m.%Y')}"
                    f" · Konfidenz: {row['confidence'] or '–'}</span>",
                    unsafe_allow_html=True)

with st.expander("Rohdaten (Tabellen)"):
    tab1, tab2, tab3 = st.tabs(["Stimmung/Energie", "Schlaf", "Gewohnheiten"])
    with tab1:
        st.dataframe(moods.sort_values("date", ascending=False),
                     use_container_width=True, hide_index=True)
    with tab2:
        st.dataframe(data["sleep"].sort_values("date", ascending=False),
                     use_container_width=True, hide_index=True)
    with tab3:
        st.dataframe(habits.sort_values("date", ascending=False) if not habits.empty
                     else pd.DataFrame(), use_container_width=True, hide_index=True)

st.caption("Kompass spiegelt deine eigenen Daten — keine Bewertung, keine Diagnose.")
