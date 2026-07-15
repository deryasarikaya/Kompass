"""Menschen — wie Beziehungen und Kontakt auf dein Leben und deine Stimmung
wirken: Wirkung pro Person, Konflikt-Verlauf, soziale Bilanz.

Mirror only: the numbers show co-occurrence in YOUR days, not verdicts about
people. A person with a negative delta is not "bad" — the chart just shows how
those days went for you.
"""
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from webapp_pages.shared import (
    C_ENERGIE, C_NEGATIV, C_NEUTRAL, C_POSITIV, C_STIMMUNG, INK_MUTED,
    base_layout, daily_mean, load_frames, range_picker,
)

MIN_DAYS = 3

st.title("👥 Menschen")

days = range_picker("menschen_range")
data = load_frames(days)
rel = data["relationships"]
moods = data["moods"]

if rel.empty:
    st.info("Noch keine Interaktionen geloggt. Erwähn Begegnungen einfach im Check-in "
            "(„hatte heute eine schöne Zeit mit Kyan“, „Diskussion mit Andrés wegen Übergabe“).")
    st.stop()

mood_s = daily_mean(moods, "mood_score")

# ── Wirkung pro Person ───────────────────────────────────────────────────────
st.subheader("Deine Tage mit und ohne diese Menschen")
rows = []
if not mood_s.empty:
    all_days = set(mood_s.index)
    for person, group in rel.dropna(subset=["person"]).groupby("person"):
        pdays = set(group["date"])
        with_p = [mood_s[d] for d in all_days & pdays]
        without = [mood_s[d] for d in all_days - pdays]
        if len(with_p) >= MIN_DAYS and len(without) >= MIN_DAYS:
            rows.append({
                "Person": person,
                "delta": round(sum(with_p) / len(with_p) - sum(without) / len(without), 2),
                "days": len(with_p),
                "conflicts": int(group["is_conflict"].sum()),
            })
if rows:
    pf = pd.DataFrame(rows).sort_values("delta")
    fig = go.Figure(go.Bar(
        y=pf["Person"], x=pf["delta"], orientation="h",
        marker=dict(color=[C_POSITIV if v >= 0 else C_NEGATIV for v in pf["delta"]],
                    cornerradius=4),
        customdata=pf[["days", "conflicts"]],
        hovertemplate="Δ Stimmung %{x:+.1f} an %{customdata[0]} Tagen "
                      "(%{customdata[1]} Konflikte)<extra></extra>",
    ))
    fig.add_vline(x=0, line_color=INK_MUTED, line_width=1)
    fig.update_layout(xaxis_title="Δ Stimmung an Tagen mit dieser Person (1–10-Skala)")
    fig.update_yaxes(gridcolor="rgba(0,0,0,0)")
    fig.update_xaxes(gridcolor="#e1e0d9")
    st.plotly_chart(base_layout(fig, height=max(260, 60 * len(pf))), use_container_width=True)
    st.caption("Lesart: So lag deine Stimmung an Tagen mit Kontakt zu dieser Person im "
               "Vergleich zu Tagen ohne. Das ist Gleichzeitigkeit, kein Urteil — Konflikttage "
               "und schöne Tage stecken beide drin.")
else:
    st.caption(f"Für diese Auswertung brauche ich mindestens {MIN_DAYS} Tage mit und ohne "
               "die jeweilige Person plus Stimmungsdaten.")

# ── Interaktions-Verlauf ─────────────────────────────────────────────────────
st.subheader("Interaktionen im Verlauf")
rel_plot = rel.dropna(subset=["person"]).copy()
rel_plot["intensity"] = rel_plot["intensity"].fillna(5)
type_color = {"Konflikt": C_NEGATIV, "positiv": C_STIMMUNG, "neutral": INK_MUTED}
fig = go.Figure()
for itype, group in rel_plot.groupby(rel_plot["interaction_type"].fillna("neutral")):
    fig.add_trace(go.Scatter(
        x=group["date"], y=group["intensity"], mode="markers", name=itype,
        marker=dict(size=12, color=type_color.get(itype, INK_MUTED),
                    symbol="diamond" if itype == "Konflikt" else "circle",
                    line=dict(color="#fcfcfb", width=1.5)),
        customdata=group[["person"]].fillna(""),
        hovertemplate="%{customdata[0]} · Intensität %{y}/10<extra>" + str(itype) + "</extra>",
    ))
fig.update_layout(yaxis_title="Intensität (1–10)", hovermode="closest")
st.plotly_chart(base_layout(fig, ymax=10.5, height=280), use_container_width=True)

conflicts = rel[rel["is_conflict"] == True]  # noqa: E712
c1, c2, c3 = st.columns(3)
c1.metric("Interaktionen gesamt", len(rel))
c2.metric("davon Konflikte", len(conflicts))
c3.metric("Ø Konflikt-Intensität",
          f"{conflicts['intensity'].dropna().mean():.1f}/10" if not conflicts.empty
          and conflicts["intensity"].notna().any() else "–")

# ── Soziale Bilanz ───────────────────────────────────────────────────────────
social = data["social"]
if not social.empty:
    st.subheader("Soziale Bilanz")
    social_sorted = social.sort_values("date")
    fig = go.Figure(go.Bar(
        x=social_sorted["date"],
        y=[1] * len(social_sorted),
        marker=dict(
            color=[C_ENERGIE if v else C_NEUTRAL for v in social_sorted["met_people"].fillna(False)],
            cornerradius=2,
        ),
        customdata=social_sorted[["met_people"]].fillna(False),
        hovertemplate="%{x}: %{customdata[0]}<extra>echter Kontakt</extra>",
        showlegend=False,
    ))
    fig.update_layout(height=140, yaxis=dict(visible=False), bargap=0.25)
    fig.update_xaxes(showgrid=False)
    st.plotly_chart(base_layout(fig, height=140), use_container_width=True)
    real = int(social["met_people"].fillna(False).sum())
    st.caption(f"Blau = Tag mit echtem Kontakt ({real} von {len(social)} geloggten Tagen). "
               "Lange graue Strecken sind bei dir ein bekannter Stimmungs-Trigger — "
               "die Nudges achten darauf.")

with st.expander("Alle Interaktionen (Tabelle)"):
    st.dataframe(rel.sort_values("date", ascending=False),
                 use_container_width=True, hide_index=True)
