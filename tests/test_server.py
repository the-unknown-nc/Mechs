"""Tests : API serveur (administration, monde, économie)."""

import pytest

from fastapi.testclient import TestClient

from mechs.server import create_app


@pytest.fixture
def client():
    app = create_app()
    with TestClient(app) as c:
        yield c


def test_full_admin_flow(client):
    r = client.post("/admin/world", json={"seed": 42, "n_districts": 9})
    assert r.status_code == 200
    assert r.json()["seed"] == 42

    r = client.post("/admin/blueprints", json={
        "id": "bp-1", "name": "Sentinelle",
        "layout": [{"def_id": "autocannon", "x": 0, "y": 0},
                   {"def_id": "battery", "x": 1, "y": 0},
                   {"def_id": "wheels", "x": 2, "y": 0},
                   {"def_id": "armor_plate", "x": 0, "y": 1}],
        "tested": True, "validated": True,
    })
    assert r.status_code == 200

    r = client.post("/admin/gangs", json={"name": "Forgerons",
                                          "traits": ["aggressive", "organised"],
                                          "budget": 20000})
    assert r.status_code == 200
    gang_id = r.json()["id"]

    r = client.post(f"/admin/gangs/{gang_id}/blueprint/bp-1")
    assert r.status_code == 200

    r = client.post("/admin/tick", json={"dt": 1.0, "count": 120})
    assert r.status_code == 200
    body = r.json()
    assert body["time"] == 120.0

    r = client.get("/world/state")
    assert r.status_code == 200
    assert r.json()["gangs"][gang_id]["name"] == "Forgerons"

    r = client.post("/admin/world/pause")
    assert r.json()["paused"] is True
    r = client.post("/admin/world/resume")
    assert r.json()["paused"] is False


def test_market_and_auction_endpoints(client):
    client.post("/admin/world", json={"seed": 7, "n_districts": 6})
    r = client.post("/market/buy", params={"def_id": "autocannon", "qty": 1})
    assert r.status_code == 200
    assert r.json()["budget"] < 5000.0


def test_requires_world(client):
    from mechs.server import WorldStore
    WorldStore.world = None
    WorldStore.sim = None
    r = client.get("/world/state")
    assert r.status_code == 404


def test_websocket_streams_state(client):
    client.post("/admin/world", json={"seed": 3, "n_districts": 6})
    with client.websocket_connect("/ws") as ws:
        msg = ws.receive_json()
        assert "seed" in msg and "districts" in msg
