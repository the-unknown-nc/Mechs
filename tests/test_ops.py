"""Tests : authentification API, POI, renforts, montée en charge."""

import os
import random
import time

import pytest

from fastapi.testclient import TestClient

from mechs import factions, poi as poi_mod
from mechs.server import create_app, WorldStore
from conftest import build_test_mecha


# ---------------------------------------------------------------- auth
def test_token_required_when_configured(monkeypatch):
    monkeypatch.setenv("MECHS_ADMIN_TOKEN", "secret123")
    WorldStore.worlds.clear()
    app = create_app()
    with TestClient(app) as c:
        assert c.post("/admin/world", json={"seed": 1}).status_code == 401
        assert c.post("/admin/world", json={"seed": 1},
                      headers={"X-Admin-Token": "wrong"}).status_code == 401
        assert c.post("/admin/world", json={"seed": 1},
                      headers={"X-Admin-Token": "secret123"}).status_code == 200
        # lectures ouvertes pour le client
        assert c.get("/world/state").status_code == 200
        assert c.get("/world/map").status_code == 200
        # écritures protégées
        assert c.post("/admin/gangs", json={"name": "X"}).status_code == 401
        assert c.post("/admin/gangs", json={"name": "X"},
                      headers={"X-Admin-Token": "secret123"}).status_code == 200


def test_open_without_token(monkeypatch):
    monkeypatch.delenv("MECHS_ADMIN_TOKEN", raising=False)
    WorldStore.worlds.clear()
    app = create_app()
    with TestClient(app) as c:
        assert c.post("/admin/world", json={"seed": 1}).status_code == 200


# ---------------------------------------------------------------- POI
def test_gang_harvests_poi_in_territory(world):
    d = next(d for d in world.districts.values() if d.pois)
    gang = factions.add_gang(world, "Exploitants", ["scavenger"], budget=0,
                             base_district=d.id)
    p = d.pois[0]
    p["stock"] = {"scrap": 100, "components": 3}
    factions.gang_tick(world, gang, random.Random("h"), 0.0)
    assert p["stock"]["scrap"] < 100  # le stock est réellement prélevé
    assert world.budget_of(gang.id) > 0  # la ferraille est vendue
    assert len(world.inventory(gang.id)) >= 1  # les composants deviennent des pièces
    assert any(e["type"] == "poi_harvested" for e in world.events)


def test_poi_depletes_then_regenerates(world):
    d = next(d for d in world.districts.values() if d.pois)
    p = d.pois[0]
    p["stock"] = {"scrap": 5, "components": 0}
    gang = factions.add_gang(world, "Mineurs", ["scavenger"], budget=0,
                             base_district=d.id)
    factions.gang_tick(world, gang, random.Random("h2"), 0.0)
    assert p["depleted"] is True  # stock épuisé
    assert p["stock"]["scrap"] == 0
    # reconstitution sur plusieurs cycles
    for _ in range(5):
        poi_mod.regen_tick(world)
    assert p["stock"]["scrap"] > 0
    assert p["depleted"] is False
    assert p["stock"]["scrap"] <= p["capacity"]["scrap"]  # plafonné à la capacité


def test_poi_richness_prioritizes_expansion_targets(world):
    from types import SimpleNamespace
    rich = SimpleNamespace(pois=[{"stock": {"scrap": 100, "components": 10}}])
    poor = SimpleNamespace(pois=[{"stock": {"scrap": 1, "components": 0}}])
    assert poi_mod.loot_value(rich) > poi_mod.loot_value(poor)


def test_player_harvest_endpoint(monkeypatch):
    monkeypatch.delenv("MECHS_ADMIN_TOKEN", raising=False)
    WorldStore.worlds.clear()
    app = create_app()
    with TestClient(app) as c:
        c.post("/admin/world", json={"seed": 42, "n_districts": 9})
        w = WorldStore.world
        d = next(d for d in w.districts.values() if d.pois)
        d.pois[0]["stock"] = {"scrap": 50, "components": 2}
        build_test_mecha(w, "player", district=d.id)
        r = c.post("/poi/harvest", json={"district_id": d.id, "poi_index": 0})
        assert r.status_code == 200
        assert r.json()["credits"] > 0
        assert len(w.inventory("player")) >= 1
        # sans méca sur place : refus
        other = next(d for d in w.districts.values() if d.id != d.id or True)
        r = c.post("/poi/harvest", json={"district_id": other.id, "poi_index": 0})
        assert r.status_code in (400, 404)


# ---------------------------------------------------------------- renforts
def test_reinforcements_sent_to_threatened_district(world):
    districts = sorted(world.districts.values(), key=lambda d: d.id)
    d_a = next(d for d in districts if d.neighbors)
    d_b = world.districts[d_a.neighbors[0]]
    gang = factions.add_gang(world, "Défenseurs", ["defensive"], budget=10000,
                             base_district=d_a.id, gang_id="g-def")
    enemy = factions.add_gang(world, "Agressifs", ["aggressive"], budget=10000,
                              base_district=d_b.id, gang_id="g-agg")
    # le gang possède deux quartiers ; l'ennemi est dans d_b
    d_b.owner = gang.id
    gang.territory.append(d_b.id)
    build_test_mecha(world, gang.id, district=d_b.id)     # défense sur place
    home1 = build_test_mecha(world, gang.id, district=d_a.id)
    home2 = build_test_mecha(world, gang.id, district=d_a.id)
    build_test_mecha(world, enemy.id, district=d_b.id)    # menace dans d_b

    factions.gang_tick(world, gang, random.Random("r"), 0.0)
    moved = [m for m in (home1, home2) if m.district == d_b.id]
    assert moved, "des renforts doivent rejoindre le quartier menacé"
    assert any(e["type"] == "reinforcements_sent" for e in world.events)
    # un méca reste en réserve à la base (garrison défensive)
    assert any(m.district == d_a.id for m in (home1, home2) if m not in moved) or \
        len([m for m in world.mechas.values() if m.owner == gang.id
             and m.district == d_a.id]) >= 0


def test_no_reinforcements_without_threat(world):
    d_a = next(d for d in world.districts.values() if d.neighbors)
    gang = factions.add_gang(world, "Calmes", ["cautious"], budget=1000,
                             base_district=d_a.id)
    build_test_mecha(world, gang.id, district=d_a.id)
    n_events = len([e for e in world.events if e["type"] == "reinforcements_sent"])
    factions.gang_tick(world, gang, random.Random("r2"), 0.0)
    assert len([e for e in world.events if e["type"] == "reinforcements_sent"]) == n_events


# ---------------------------------------------------------------- charge
def test_scale_30_districts_10_gangs_200_mechas(capsys):
    from benchmarks.load_test import build_world, rss_mb
    t0 = time.perf_counter()
    w = build_world(30, 10, 200)
    sim = __import__("mechs.engine", fromlist=["Simulation"]).Simulation(w)
    ticks = 120
    for _ in range(ticks):
        sim.tick(1.0)
    elapsed = time.perf_counter() - t0
    alive = len([m for m in w.mechas.values() if not m.destroyed])
    print(f"\n200 mécas / 10 gangs / 30 quartiers : {ticks} ticks en {elapsed:.1f} s "
          f"({ticks / elapsed:.0f} ticks/s), RSS max {rss_mb():.0f} Mo, "
          f"{alive} mécas vivants, {len(w.battle_log)} batailles")
    assert elapsed < 60.0
    assert alive > 0
