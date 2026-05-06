"""Pytest API contract and flow tests for ClearGive."""

from __future__ import annotations

import io
import time

import pytest

import app as app_module


@pytest.fixture()
def client(monkeypatch, tmp_path):
    app_module.app.config.update(TESTING=True)
    monkeypatch.setattr(app_module.storage, "save_chain", lambda blockchain: None)
    monkeypatch.setattr(app_module.storage, "get_donor_email", lambda donor_id: None)
    monkeypatch.setattr(app_module, "UPLOAD_DIR", str(tmp_path))

    with app_module.app.test_client() as test_client:
        yield test_client


def _nonce(client):
    response = client.get("/api/nonce")
    assert response.status_code == 200
    payload = response.get_json()
    assert payload["success"] is True
    return payload["nonce"], payload["timestamp"]


def _post_json(client, path, payload):
    nonce, timestamp = _nonce(client)
    response = client.post(path, json={**payload, "nonce": nonce, "timestamp": timestamp})
    return response, response.get_json()


def test_nonce_chain_and_stats_contract(client):
    response = client.get("/api/chain")
    payload = response.get_json()

    assert response.status_code == 200
    assert payload["success"] is True
    assert isinstance(payload["valid"], bool)
    assert "message" in payload
    assert "chain" in payload

    response = client.get("/api/stats")
    stats = response.get_json()
    assert response.status_code == 200
    assert stats["success"] is True
    assert "total_amount" in stats


def test_donor_registration_donation_and_tracking(client, monkeypatch):
    monkeypatch.setattr(
        app_module.storage,
        "register_donor",
        lambda name, pin, hint="", email="": app_module.privacy.register(name, pin),
    )
    monkeypatch.setattr(
        app_module.storage,
        "recover_donor_id",
        lambda name, pin: (app_module.privacy.verify(name, pin), ""),
    )

    donor_name = f"Research Donor {int(time.time())}"
    pin = "1234"

    response, payload = _post_json(client, "/api/donor/register", {
        "name": donor_name,
        "pin": pin,
        "email": "research@example.com",
    })
    assert response.status_code == 200
    assert payload["success"] is True
    donor_id = payload["donor_id"]

    response, payload = _post_json(client, "/api/donate", {
        "donor_id": donor_id,
        "amount": 250,
        "cause": "Education",
        "impact": "Pytest contract donation",
    })
    assert response.status_code == 200
    assert payload["success"] is True
    assert payload["block_index"] > 0

    response, payload = _post_json(client, "/api/donor/track", {
        "name": donor_name,
        "pin": pin,
    })
    assert response.status_code == 200
    assert payload["success"] is True
    assert payload["count"] >= 1


def test_auditor_session_dashboard_and_reject_flow(client):
    if not app_module.AUDITOR_USER or not app_module.AUDITOR_PASS:
        pytest.skip("Auditor credentials are not configured")

    block = app_module.bc.add_block("pytest_auditor", 125, "Education", "Audit flow")

    response, payload = _post_json(client, "/api/auditor/login", {
        "username": app_module.AUDITOR_USER,
        "password": app_module.AUDITOR_PASS,
    })
    assert response.status_code == 200
    assert payload["success"] is True

    response = client.get("/api/auditor/dashboard")
    dashboard = response.get_json()
    assert response.status_code == 200
    assert dashboard["success"] is True
    assert "all_blocks" in dashboard
    assert "stats" in dashboard

    response, payload = _post_json(client, "/api/auditor/verify", {
        "block_index": block.index,
        "decision": "reject",
        "notes": "Rejected by pytest",
    })
    assert response.status_code == 200
    assert payload["success"] is True
    assert payload["new_status"] == "rejected"


def test_upload_requires_ngo_session_and_nonce(client):
    response = client.post(
        "/api/upload-pdf",
        data={"file": (io.BytesIO(b"%PDF-1.4\nmock"), "proof.pdf")},
        content_type="multipart/form-data",
    )
    assert response.status_code == 401

    with client.session_transaction() as session:
        session["ngo_id"] = "pytest_ngo"
        session["ngo_name"] = "Pytest NGO"

    nonce, timestamp = _nonce(client)
    response = client.post(
        "/api/upload-pdf",
        data={
            "file": (io.BytesIO(b"%PDF-1.4\nmock"), "proof.pdf"),
            "nonce": nonce,
            "timestamp": str(timestamp),
        },
        content_type="multipart/form-data",
    )
    payload = response.get_json()
    assert response.status_code == 200
    assert payload["success"] is True
    assert payload["mime"] == "application/pdf"
