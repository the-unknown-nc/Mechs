"""Tests : endpoints d'administration (phase G) et missions via API."""

import pytest

from fastapi.testclient import TestClient

from mechs.server import create_app, WorldStore


@pytest.fixture
def client():
    app = create_app()
    with TestClient(app) as c:
        WorldStore.worlds.clear()
        yield c


def _create_world(client):
    r = client.post("/admin/world", json={"seed": 42, "n_districts": 9})
    assert r.status_code == 200


def test_regenerate_endpoint(client):
    _create_world(client)
    r = client.post("/admin/world/regenerate", json={"what": "terrain", "seed": 3})
    assert r.status_code == 200
    r = client.post("/admin/world/regenerate", json={"what": "inconnu"})
    assert r.status_code == 400


def test_duplicate_switch_and_list(client):
    _create_world(client)
    r = client.post("/admin/world/duplicate", json={"world_id": "world-2"})
    assert r.status_code == 200
    assert set(r.json()["worlds"]) == {"world-1", "world-2"}
    r = client.post("/admin/world/switch", json={"world_id": "world-2"})
    assert r.json()["active"] == "world-2"
    r = client.get("/admin/worlds")
    assert r.json()["active"] == "world-2"
    r = client.post("/admin/world/duplicate", json={"world_id": "world-2"})
    assert r.status_code == 409


def test_commit_reset_endpoint(client):
    _create_world(client)
    client.post("/admin/gangs", json={"name": "G", "traits": ["aggressive"]})
    r = client.post("/admin/world/commit-config")
    assert r.status_code == 200
    active = client.get("/admin/worlds").json()["active"]
    n_gangs = len(client.get("/world/state").json()["gangs"])
    # mutation postérieure : supprimée par le reset
    client.post("/admin/gangs", json={"name": "G2", "traits": ["cautious"]})
    r = client.post("/admin/world/reset")
    assert r.status_code == 200
    assert len(client.get("/world/state").json()["gangs"]) == n_gangs


def test_simulate_test_endpoint(client):
    _create_world(client)
    client.post("/admin/gangs", json={"name": "G", "traits": ["aggressive"], "budget": 50000})
    r = client.post("/admin/simulate-test", json={"days": 1})
    assert r.status_code == 200
    body = r.json()
    assert body["days"] == 1 and "territory" in body and "battles" in body


def test_preview_endpoint(client):
    _create_world(client)
    client.post("/admin/gangs", json={"name": "G", "traits": ["trader"]})
    r = client.get("/admin/preview")
    assert r.status_code == 200
    assert len(r.json()["districts"]) == 9
    assert len(r.json()["gangs"]) == 1


def test_missions_endpoints(client):
    _create_world(client)
    # force des missions via ticks ; sinon injection directe pour test déterministe
    from mechs import missions as missions_mod
    world = WorldStore.world
    from mechs.world import create_world  # noqa: F401
    m = missions_mod.Mission(id="m-api", mtype="explore",
                             district=next(iter(world.districts)), reward=150)
    world.missions[m.id] = m
    r = client.get("/missions")
    assert r.status_code == 200 and len(r.json()) == 1
    r = client.post("/missions/m-api/accept")
    assert r.status_code == 200 and r.json()["status"] == "active"
    r = client.post("/missions/m-api/accept")
    assert r.status_code == 400
    r = client.get("/missions", params={"status": "active"})
    assert len(r.json()) == 1
