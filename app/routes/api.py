"""Small JSON/utility API: health check, knowledge paste-import, persona,
insights, and a simple CSV export (§11, on-demand, low priority).

Single-user app behind an unguessable Render URL + Twilio-side validation for
the webhook; these admin endpoints carry no PII beyond Derya's own data. If the
app ever gets a public domain, add an API token here.
"""
import csv
import io
from datetime import date, timedelta

from flask import Blueprint, jsonify, request, Response

from app.db import session_scope
from app.models import (
    Body, Faith, Insight, Medication, Mood, Relationship, Sleep, Social, Stress,
    get_setting,
)
from app.services.knowledge_sync import import_text
from app.services.persona import get_persona_text, set_persona

api_bp = Blueprint("api", __name__)


@api_bp.route("/")
def index():
    """This server has no homepage by design — it's a webhook backend for
    Twilio, not a website. Visit the web app (streamlit run webapp.py) for a
    browser UI, or use /health to confirm the server is up."""
    return jsonify({
        "app": "kompass",
        "status": "ok",
        "hinweis": "Das ist der WhatsApp-Webhook-Server, keine Webseite zum Ansehen. "
                   "Für die Browser-Oberfläche: streamlit run webapp.py",
        "endpoints": ["/health", "/webhook/twilio", "/api/insights", "/api/export.csv"],
    })


@api_bp.route("/health")
def health():
    return jsonify({"status": "ok", "app": "kompass"})


@api_bp.route("/api/knowledge/import", methods=["POST"])
def knowledge_import():
    """Paste endpoint (§12 level 1). Body: {"text": "...", "source": "chatgpt"|"claude"}"""
    data = request.get_json(silent=True) or {}
    text = data.get("text", "")
    source = data.get("source", "chatgpt")
    if not text.strip():
        return jsonify({"error": "text is required"}), 400
    with session_scope() as session:
        result = import_text(session, text, source=source)
    return jsonify(result)


@api_bp.route("/api/persona", methods=["GET", "POST"])
def persona():
    with session_scope() as session:
        if request.method == "POST":
            data = request.get_json(silent=True) or {}
            message = set_persona(
                session,
                preset=data.get("preset"),
                custom_prompt=data.get("custom_prompt"),
            )
            return jsonify({"message": message})
        return jsonify({
            "preset": get_setting(session, "persona_preset", "direkt"),
            "prompt": get_persona_text(session),
        })


@api_bp.route("/api/insights")
def insights():
    with session_scope() as session:
        rows = session.query(Insight).order_by(Insight.created_at.desc()).limit(50).all()
        return jsonify([
            {
                "created_at": r.created_at.isoformat(), "type": r.type,
                "content": r.content, "confidence": r.confidence,
                "domains": r.domains_involved,
            } for r in rows
        ])


EXPORT_TABLES = {
    "mood": (Mood, ["date", "mood_score", "energy_score", "stress_level", "emotions", "preoccupation", "note"]),
    "stress": (Stress, ["date", "stress_level", "stressors", "body_signals", "felt_capacity", "notes"]),
    "medication": (Medication, ["date", "substance", "dose_mg", "taken_at", "intake_order", "subjective_effect", "notes"]),
    "sleep": (Sleep, ["date", "hours", "quality", "notes"]),
    "body": (Body, ["date", "weight_kg", "steps", "physical_activity"]),
    "social": (Social, ["date", "met_people", "social_energy", "alone_time_hours", "felt_isolated"]),
    "relationships": (Relationship, ["date", "person", "interaction_type", "intensity", "is_conflict"]),
    "faith": (Faith, ["date", "practice", "duration_min", "closeness_felt"]),
}


@api_bp.route("/api/export.csv")
def export_csv():
    """CSV export: /api/export.csv?table=mood&days=90"""
    table = request.args.get("table", "mood")
    days = int(request.args.get("days", 90))
    if table not in EXPORT_TABLES:
        return jsonify({"error": f"unknown table, choose one of {sorted(EXPORT_TABLES)}"}), 400
    model, columns = EXPORT_TABLES[table]
    since = date.today() - timedelta(days=days)

    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(columns)
    with session_scope() as session:
        for row in session.query(model).filter(model.date >= since).order_by(model.date).all():
            writer.writerow([getattr(row, c) for c in columns])
    return Response(
        buffer.getvalue(), mimetype="text/csv",
        headers={"Content-Disposition": f"attachment; filename=kompass_{table}.csv"},
    )
