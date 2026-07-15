"""Shared helpers for the web app: validated palette, chart layout, data loaders.

Chart conventions (see dataviz reference): one y-axis per chart, fixed series
colors (a series keeps its color on every page), colorblind-safe palette,
raw-data tables available.
"""
from datetime import date, timedelta

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from app.db import SessionLocal

# Validated categorical palette — fixed slot order, identical on every page.
C_ENERGIE = "#2a78d6"     # slot 1 blue
C_STIMMUNG = "#1baf7a"    # slot 2 aqua
C_STRESS = "#eda100"      # slot 3 yellow
C_SCHLAF = "#4a3aa7"      # slot 5 violet (sleep quality accents)
C_POSITIV = "#2a78d6"     # diverging cool pole
C_NEGATIV = "#e34948"     # diverging warm pole
C_NEUTRAL = "#e1e0d9"     # gridline gray
INK_MUTED = "#898781"


def base_layout(fig: go.Figure, ymax: float | None = None, height: int = 320) -> go.Figure:
    fig.update_layout(
        template="plotly_white", height=height,
        margin=dict(l=10, r=10, t=10, b=10),
        legend=dict(orientation="h", y=1.12, x=0),
        hovermode="x unified",
        yaxis=dict(gridcolor="#e1e0d9", rangemode="tozero"),
        xaxis=dict(showgrid=False),
        font=dict(family="system-ui, 'Segoe UI', sans-serif"),
    )
    if ymax:
        fig.update_yaxes(range=[0, ymax])
    return fig


def daily_mean(df: pd.DataFrame, col: str) -> pd.Series:
    """Collapse multiple check-ins per day to a daily mean."""
    if df.empty or col not in df:
        return pd.Series(dtype=float)
    return df.dropna(subset=[col]).groupby("date")[col].mean()


def range_picker(key: str = "range") -> int:
    label = st.radio(
        "Zeitraum", ["7 Tage", "30 Tage", "90 Tage", "1 Jahr"],
        index=1, horizontal=True, key=key,
    )
    return {"7 Tage": 7, "30 Tage": 30, "90 Tage": 90, "1 Jahr": 365}[label]


@st.cache_data(ttl=120)
def load_frames(days: int) -> dict:
    """All domain tables for the chosen window, as DataFrames."""
    from app.models import (
        Belief, Body, Cycle, ExternalContext, Faith, Habit, HabitLog, Insight,
        Medication, Mood, Project, Relationship, Sleep, Social, Stress,
    )
    since = date.today() - timedelta(days=days)
    session = SessionLocal()
    try:
        def frame(model, cols):
            rows = session.query(model).filter(model.date >= since).all()
            return pd.DataFrame([{c: getattr(r, c) for c in cols} for r in rows])

        habit_rows = (
            session.query(HabitLog, Habit.name)
            .join(Habit, Habit.id == HabitLog.habit_id)
            .filter(HabitLog.date >= since).all()
        )
        habits = pd.DataFrame([
            {"date": l.date, "habit": name, "done": l.done, "barrier": l.barrier_category}
            for l, name in habit_rows
        ])
        insights = pd.DataFrame([
            {"created_at": i.created_at, "type": i.type, "content": i.content,
             "confidence": i.confidence}
            for i in session.query(Insight).order_by(Insight.created_at.desc()).limit(20).all()
        ])
        return {
            "moods": frame(Mood, ["date", "mood_score", "energy_score", "stress_level", "emotions"]),
            "stress": frame(Stress, ["date", "stress_level", "stressors", "felt_capacity"]),
            "sleep": frame(Sleep, ["date", "hours", "quality"]),
            "body": frame(Body, ["date", "weight_kg", "physical_activity"]),
            "meds": frame(Medication, ["date", "dose_mg", "taken_at", "intake_order",
                                       "subjective_effect", "perceived_wear_off"]),
            "cycle": frame(Cycle, ["date", "cycle_day", "phase", "endometriosis_flare", "flare_level"]),
            "relationships": frame(Relationship, ["date", "person", "interaction_type",
                                                  "intensity", "is_conflict", "notes"]),
            "social": frame(Social, ["date", "met_people", "social_energy", "felt_isolated"]),
            "faith": frame(Faith, ["date", "practice", "closeness_felt"]),
            "projects": frame(Project, ["date", "project_name", "worked_today"]),
            "beliefs": frame(Belief, ["date", "statement", "polarity", "theme"]),
            "external": frame(ExternalContext, ["date", "pressure_change"]),
            "habits": habits,
            "insights": insights,
        }
    finally:
        session.close()


@st.cache_data(ttl=300)
def load_phases(days: int) -> pd.DataFrame:
    """Cycle phase per calendar day (from logs where present, computed otherwise)."""
    from app.services.cycle import cycle_info
    session = SessionLocal()
    try:
        rows = []
        for offset in range(days):
            d = date.today() - timedelta(days=offset)
            info = cycle_info(session, d)
            if info:
                rows.append({"date": d, "phase": info["phase"], "cycle_day": info["cycle_day"]})
        return pd.DataFrame(rows)
    finally:
        session.close()


def series_line(fig: go.Figure, series: pd.Series, name: str, color: str) -> None:
    if not series.empty:
        fig.add_trace(go.Scatter(
            x=series.index, y=series.values, name=name, mode="lines+markers",
            line=dict(color=color, width=2), marker=dict(size=8), connectgaps=True,
        ))
