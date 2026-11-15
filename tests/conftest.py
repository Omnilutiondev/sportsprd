from __future__ import annotations

import os
import tempfile
from pathlib import Path

_TMP = Path(tempfile.mkdtemp(prefix="sportsprd-test-"))
os.environ.setdefault("DATABASE_PATH", str(_TMP / "sports.sqlite"))
os.environ.setdefault("DATA_DIR", str(_TMP / "data"))
os.environ.setdefault("APP_ENV", "test")

import pytest  # noqa: E402

from app import db  # noqa: E402


@pytest.fixture()
def client():
    from fastapi.testclient import TestClient

    from app.main import app

    db.init_db()
    with TestClient(app) as c:
        yield c


@pytest.fixture()
def conn():
    db.init_db()
    c = db.connect()
    yield c
    c.close()
