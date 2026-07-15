"""Körper & Elvanse — Schlaf im Detail, Gewichtsverlauf (nur Daten, keine
Ziele), Elvanse-Einnahmen mit Split-Muster und subjektiver Wirkung, Zyklus &
Endometriose-Flares.

Guardrail note: everything here is retrospective mirroring. No target lines on
weight, no "optimal dose" markers — the charts show what was, never what should be.
"""
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from webapp_pages.shared import (
    C_ENERGIE, C_NEGATIV, C_SCHLAF, C_STIMMUNG, INK_MUTED,
    base_layout, daily_mean, load_frames, load_phases, range_picker,
)

st.title("🌙 Körper & Elvanse")

days = range_picker("koerper_range")
data = load_frames(days)

# ── Schlaf ───────────────────────────────────────────────────────────────────
st.subheader("Schlaf")
sleep = data["sleep"]
if not sleep.empty:
    hours_s = daily_mean(sleep, "hours")
    quality_s = daily_mean(sleep, "quality")
    left, right = st.columns(2)
    with left:
        fig = go.Figure(go.Bar(
            x=hours_s.index, y=hours_s.values, name="Stunden",
            marker=dict(color=C_ENERGIE, cornerradius=4),
        ))
        fig.add_hline(y=6, line_dash="dot", line_color=INK_MUTED,
                      annotation_text="6h", annotation_font_color=INK_MUTED)
        st.plotly_chart(base_layout(fig), use_container_width=True)
        st.caption(f"Ø {hours_s.mean():.1f}h · {int((hours_s < 6).sum())} Nächte unter 6h")
    with right:
        fig = go.Figure()
        if not quality_s.empty:
            fig.add_trace(go.Scatter(
                x=quality_s.index, y=quality_s.values, name="Qualität (1–10)",
                mode="lines+markers", line=dict(color=C_SCHLAF, width=2),
                marker=dict(size=8), connectgaps=True,
            ))
            st.plotly_chart(base_layout(fig, ymax=10.5), use_container_width=True)
            st.caption("Schlafqualität, wie du sie empfunden hast")
        else:
            st.caption("Noch keine Qualitäts-Angaben.")
else:
    st.caption("Noch keine Schlaf-Daten.")

# ── Gewicht ──────────────────────────────────────────────────────────────────
body = data["body"]
weight = body.dropna(subset=["weight_kg"]) if not body.empty else pd.DataFrame()
if not weight.empty:
    st.subheader("Gewicht")
    weight_s = daily_mean(weight, "weight_kg")
    fig = go.Figure(go.Scatter(
        x=weight_s.index, y=weight_s.values, name="kg", mode="lines+markers",
        line=dict(color=C_STIMMUNG, width=2), marker=dict(size=8), connectgaps=True,
    ))
    fig.update_layout(yaxis=dict(rangemode="normal"))  # weight doesn't start at 0
    st.plotly_chart(base_layout(fig), use_container_width=True)
    st.caption("Nur Verlaufsdaten für Korrelationen — Kompass setzt keine Gewichtsziele.")

# ── Elvanse ──────────────────────────────────────────────────────────────────
st.subheader("Elvanse")
meds = data["meds"]
if not meds.empty:
    pivot = meds.pivot_table(index="date", columns="intake_order",
                             values="dose_mg", aggfunc="sum").sort_index()
    times = meds.pivot_table(index="date", columns="intake_order",
                             values="taken_at", aggfunc="first")
    fig = go.Figure()
    shades = ["#2a78d6", "#6da7ec", "#b7d3f6"]  # one sequential hue, stepped per intake
    for i, order in enumerate(sorted(c for c in pivot.columns if c is not None)):
        hover_times = times[order].reindex(pivot.index).fillna("?") if order in times else "?"
        fig.add_trace(go.Bar(
            x=pivot.index, y=pivot[order], name=f"{int(order)}. Einnahme",
            marker=dict(color=shades[min(i, 2)], cornerradius=4),
            customdata=hover_times,
            hovertemplate="%{y:g}mg um %{customdata}<extra>" + f"{int(order)}. Einnahme</extra>",
        ))
    fig.update_layout(barmode="stack", bargap=0.3)
    st.plotly_chart(base_layout(fig), use_container_width=True)

    daily_total = meds.groupby("date")["dose_mg"].sum()
    effect_s = daily_mean(meds, "subjective_effect")
    split_mode = meds.groupby("date")["intake_order"].max().dropna().mode()
    c1, c2, c3 = st.columns(3)
    c1.metric("Ø Tagesdosis", f"{daily_total.mean():.0f}mg")
    c2.metric("Häufigstes Split-Muster",
              f"{int(split_mode.iat[0])} Einnahme(n)/Tag" if not split_mode.empty else "–")
    c3.metric("Ø subjektive Wirkung", f"{effect_s.mean():.1f}/10" if not effect_s.empty else "–")

    if not effect_s.empty:
        fig = go.Figure(go.Scatter(
            x=effect_s.index, y=effect_s.values, name="Wirkung (1–10)",
            mode="lines+markers", line=dict(color=C_SCHLAF, width=2),
            marker=dict(size=8), connectgaps=True,
        ))
        st.plotly_chart(base_layout(fig, ymax=10.5, height=260), use_container_width=True)
        st.caption("Subjektive Wirkung pro Tag — dein eigenes Archiv, keine Empfehlung.")
    with st.expander("Alle Einnahmen (Tabelle)"):
        st.dataframe(meds.sort_values(["date", "intake_order"], ascending=[False, True]),
                     use_container_width=True, hide_index=True)
else:
    st.caption("Noch keine Elvanse-Logs. Erwähn Einnahmen einfach im Check-in "
               "(„20mg um 8, nochmal 20 um 14 Uhr“).")

# ── Zyklus ───────────────────────────────────────────────────────────────────
st.subheader("Zyklus & Endometriose")
phases = load_phases(days)
if not phases.empty:
    current = phases.iloc[0]
    st.markdown(f"**Heute: Zyklustag {int(current['cycle_day'])} ({current['phase']})**")

cycle = data["cycle"]
flares = cycle[cycle["endometriosis_flare"] == True] if not cycle.empty else pd.DataFrame()  # noqa: E712
if not flares.empty:
    fig = go.Figure(go.Scatter(
        x=flares["date"], y=flares["flare_level"].fillna(5),
        mode="markers", name="Flare (Stärke 1–10)",
        marker=dict(size=14, color=C_NEGATIV, symbol="diamond"),
    ))
    st.plotly_chart(base_layout(fig, ymax=10.5, height=240), use_container_width=True)
    st.caption(f"{len(flares)} Endometriose-Flares im Zeitraum — Zusammenhänge dazu "
               "findest du unter „Zusammenhänge“.")
elif not cycle.empty:
    st.caption("Keine Flares im gewählten Zeitraum. 💛")
else:
    st.caption("Noch keine Zyklus-Symptome geloggt.")
