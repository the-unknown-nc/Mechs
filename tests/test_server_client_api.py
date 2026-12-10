"""Tests : endpoints client 2D (catalogue, inventaire, mécas, construction)."""

import pytest

from fastapi.testclient import TestClient

from mechs.server import create_app, WorldStore


@pytest.fixture
def client():
    app = create_app()
    with TestClient(app) as c:
        WorldStore.worlds.clear()
        yield c


def _world_with_player_mecha(client):
    client.post("/admin/world", json={"seed": 42, "n_districts": 9})
    client.post("/market/buy", params={"def_id": "autocannon", "qty": 1})
    client.post("/market/buy", params={"def_id": "battery", "qty": 1})
    client.post("/market/buy", params={"def_id": "wheels", "qty": 1})


def test_catalog_endpoint(client):
    _world_with_player_mecha(client)
    r = client.get("/catalog")
    assert r.status_code == 200
    defs = {d["id"]: d for d in r.json()}
    assert defs["autocannon"]["category"] == "weapon"
    assert defs["reactor"]["w"] == 2  # footprint transmis pour l'éditeur


def test_inventory_endpoint(client):
    _world_with_player_mecha(client)
    r = client.get("/inventory")
    assert r.status_code == 200
    body = r.json()
    assert body["budget"] == pytest.approx(5000 - 400 - 80 - 100)
    counts = {p["def_id"]: p["count"] for p in body["parts"]}
    assert counts["autocannon"] == 1 and counts["wheels"] == 1


def test_world_mechas_details_for_rendering(client):
    _world_with_player_mecha(client)
    r = client.post("/mechas/build", json={
        "name": "Sentinelle",
        "layout": [{"def_id": "autocannon", "x": 0, "y": 0},
                   {"def_id": "battery", "x": 1, "y": 0},
                   {"def_id": "wheels", "x": 2, "y": 0}],
    })
    assert r.status_code == 200
    mechas = client.get("/world/mechas").json()
    assert len(mechas) == 1
    m = mechas[0]
    assert m["owner"] == "player" and m["name"] == "Sentinelle"
    parts = {p["def_id"]: p for p in m["parts"]}
    assert parts["autocannon"]["category"] == "weapon"
    assert parts["battery"]["hp_fraction"] == 1.0
    # l'inventaire a été consommé
    counts = {p["def_id"]: p["count"] for p in client.get("/inventory").json()["parts"]}
    assert counts.get("autocannon", 0) == 0


def test_build_requires_parts(client):
    client.post("/admin/world", json={"seed": 1, "n_districts": 6})
    r = client.post("/mechas/build", json={
        "layout": [{"def_id": "reactor", "x": 0, "y": 0}]})
    assert r.status_code == 400
    assert "insuffisantes" in r.json()["detail"]


def test_build_validates_layout(client):
    client.post("/admin/world", json={"seed": 1, "n_districts": 6})
    client.post("/market/buy", params={"def_id": "armor_plate", "qty": 2})
    r = client.post("/mechas/build", json={
        "layout": [{"def_id": "armor_plate", "x": 0, "y": 0},
                   {"def_id": "armor_plate", "x": 0, "y": 0}]})
    assert r.status_code == 400  # chevauchement


def test_world_effects_endpoint(client):
    _world_with_player_mecha(client)
    w = WorldStore.world
    w.runtime["_projectiles"] = [{"x": 1.0, "y": 2.0, "target": "m1",
                                  "def_id": "guided_missile_pod"}]
    effects = client.get("/world/effects").json()
    assert effects and effects[0]["def_id"] == "guided_missile_pod"
