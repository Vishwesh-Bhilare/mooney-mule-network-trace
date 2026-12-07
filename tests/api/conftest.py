"""API test fixtures: in-memory SQLite replaces PostgreSQL via the get_db
dependency override, so nothing here touches the real Supabase database.
TestClient is used without a context manager so the app startup hook
(which would try the real DATABASE_URL) never runs.
"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from backend.app.core.database import Base, get_db
from backend.app.main import app
from backend.app.models.tables import (  # noqa: F401 - registers models
    Account, AccountFeature, Analysis, Dataset, Transaction,
)

TS = "2026-01-01T09:00:00+00:00"


@pytest.fixture()
def db_session():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False},
                           poolclass=StaticPool)
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine, expire_on_commit=False)
    db = Session()
    from datetime import datetime

    def ts(h):
        return datetime(2026, 1, 1, 9 + h, tzinfo=None)

    db.add_all([
        Dataset(id="ds1", filename="seed.csv", validation_report={}),
        Analysis(id="an1", dataset_id="ds1", status="done", network_count=0),
        Account(dataset_id="ds1", account_id="ACC1"),
        Account(dataset_id="ds1", account_id="ACC2"),
        Account(dataset_id="ds1", account_id="ACC3"),
        AccountFeature(analysis_id="an1", account_id="ACC1", risk=88.0, sg=70.0),
        AccountFeature(analysis_id="an1", account_id="ACC2", risk=40.0, sg=30.0),
        Transaction(dataset_id="ds1", transaction_id="TX1", source_account="ACC1",
                    destination_account="ACC2", amount=1000, timestamp=ts(0),
                    transaction_type="TRANSFER", channel="UPI"),
        Transaction(dataset_id="ds1", transaction_id="TX2", source_account="ACC2",
                    destination_account="ACC1", amount=500, timestamp=ts(1),
                    transaction_type="TRANSFER", channel="UPI"),
        Transaction(dataset_id="ds1", transaction_id="TX3", source_account="ACC3",
                    destination_account="ACC1", amount=700, timestamp=ts(2),
                    transaction_type="TRANSFER", channel="NEFT"),
    ])
    db.commit()
    yield db
    db.close()
    Base.metadata.drop_all(bind=engine)
    engine.dispose()


@pytest.fixture()
def client(db_session, monkeypatch):
    monkeypatch.setenv("ADMIN_USERNAME", "admin")
    monkeypatch.setenv("ADMIN_PASSWORD", "testpass")
    monkeypatch.setenv("ADMIN_SECRET", "test-secret")

    def override_get_db():
        yield db_session

    app.dependency_overrides[get_db] = override_get_db
    yield TestClient(app)
    app.dependency_overrides.clear()


@pytest.fixture()
def admin_headers(client):
    r = client.post("/api/admin/login", json={"username": "admin", "password": "testpass"})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}
