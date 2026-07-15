"""Kompass — personal AI companion for self-regulation, pattern detection and
health tracking via WhatsApp voice notes.
"""
import logging

from flask import Flask


def create_app() -> Flask:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )

    app = Flask(__name__)

    from app.db import init_db
    init_db()

    from app.routes.webhook import webhook_bp
    from app.routes.api import api_bp
    app.register_blueprint(webhook_bp)
    app.register_blueprint(api_bp)

    from app.scheduler import start_scheduler
    start_scheduler()

    return app
