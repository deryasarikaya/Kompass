"""Test setup: point the app at a throwaway SQLite database BEFORE any app
module is imported (config/engine are created at import time), and provide a
fresh schema per test.
"""
import os
import tempfile

_db_path = os.path.join(tempfile.gettempdir(), "kompass_test.db")
os.environ["DATABASE_URL"] = f"sqlite:///{_db_path}"
os.environ["CYCLE_START_DATE"] = ""
os.environ["ENABLE_SCHEDULER"] = "false"

import pytest  # noqa: E402

from app.db import Base, engine, SessionLocal  # noqa: E402
from app import models  # noqa: E402, F401  (register models)


@pytest.fixture()
def session():
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    s = SessionLocal()
    yield s
    s.rollback()
    s.close()
