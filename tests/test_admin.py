"""Tests : administration du monde (phase G) — regénération sélective,
duplication, reset contrôlé, simulation de test, prévisualisation."""

import pytest

from mechs import admin
from mechs.engine import Simulation
from mechs.factions import add_gang, assign_blueprint
from conftest import build_test_mecha, make_blueprint


def _state_digest(world):
    return {
        "owners": {k: v.owner for k, v in sorted(world.districts.items())},
        "time": world.time,
        "mechas": {k: [round(p.hp, 3) for p in v.parts] for k, v in sorted(world.mechas.items())},
    }


def test_regenerate_terrain_only(world):
    before_ids = sorted(world.districts)
    old_resources = {d.id: d.resources["scrap"] for d in world.districts.values()}
    admin.regenerate(world, "terrain", seed=7)
    assert sorted(world.districts) == before_ids  # les quartiers sont conservés
    assert all(d.terrain in ("desert", "plains", "mountains", "rocky",
                             "ruins", "industrial", "military", "commercial")
               for d in world.districts.values())


def test_regenerate_pois_and_resources(world):
    admin.regenerate(world, "pois", seed=3)
    assert all(len(d.pois) <= 3 for d in world.districts.values())
    admin.regenerate(world, "resources", seed=4)
    assert all("scrap" in d.resources for d in world.districts.values())


def test_regenerate_districts_keeps_gangs(world):
    gang = add_gang(world, "Survivants", ["aggressive"], budget=5000)
    admin.regenerate(world, "districts", seed=11)
    assert gang.id in world.gangs
    assert gang.territory, "le gang doit être replacé sur la nouvelle carte"
    assert world.districts[gang.base_district].owner == gang.id


def test_regenerate_gangs(world):
    add_gang(world, "Vieux", ["cautious"], budget=1000)
    n_before = len(world.gangs)
    admin.regenerate(world, "gangs", seed=5)
    assert len(world.gangs) == n_before
    assert all(g.name != "Vieux" for g in world.gangs.values())
    assert all(g.traits for g in world.gangs.values())


def test_regenerate_territories_and_bases(world):
    g1 = add_gang(world, "A", ["aggressive"], budget=1000)
    g2 = add_gang(world, "B", ["cautious"], budget=1000)
    admin.regenerate(world, "territories", seed=9)
    for d in world.districts.values():
        assert d.owner is None or d.owner in (g1.id, g2.id)
    admin.regenerate(world, "bases", seed=9)
    for gang in world.gangs.values():
        assert world.districts[gang.base_district].owner == gang.id


def test_regenerate_unknown_what(world):
    with pytest.raises(ValueError):
        admin.regenerate(world, "lune", seed=1)


def test_duplicate_is_independent(world):
    build_test_mecha(world, "player", district=next(iter(world.districts)))
    copy = admin.duplicate(world, "world-2")
    copy_sim = Simulation(copy)
    copy_sim.run(100)
    assert copy.time == pytest.approx(100.0)
    assert world.time == 0.0  # l'original n'a pas bougé
    assert copy.id == "world-2"


def test_commit_and_reset_world(world):
    d = next(iter(world.districts.values()))
    gang = add_gang(world, "Envahisseurs", ["aggressive"], budget=9000)
    d.owner = gang.id
    admin.commit_config(world)
    d.owner = None  # modification postérieure à la validation
    restored = admin.reset_world(world)
    assert restored.districts[d.id].owner == gang.id  # retour à la config validée
    assert restored.initial_config is not None  # reset répétable
    restored2 = admin.reset_world(restored)
    assert restored2.districts[d.id].owner == gang.id


def test_reset_without_commit_fails(world):
    world.initial_config = None
    with pytest.raises(ValueError):
        admin.reset_world(world)


def test_test_simulation_does_not_touch_real_world(world):
    add_gang(world, "Cobayes", ["aggressive"], budget=100000)
    before = _state_digest(world)
    report = admin.test_simulation(world, days=1, dt=60.0)
    assert report["days"] == 1 and report["ticks"] == 1440
    assert _state_digest(world) == before  # le vrai monde est intact
    assert report["territory"]  # la copie, elle, a vécu


def test_preview(world):
    add_gang(world, "Visibles", ["trader"], budget=1000)
    p = admin.preview(world)
    assert len(p["districts"]) == len(world.districts)
    assert all("color" in d for d in p["districts"])
    assert p["gangs"][0]["color"] != "#888888"
    assert isinstance(p["disputed"], list)
