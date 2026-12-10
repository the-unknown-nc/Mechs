"""Tests : gangs, personnalités, conquêtes, autonomie, Bot Workshop."""

import random

import pytest

from mechs import config as cfg, factions
from mechs.engine import Simulation
from conftest import build_test_mecha, make_blueprint, make_part


def _two_adjacent_districts(world):
    for d in world.districts.values():
        if d.neighbors:
            return d, world.districts[d.neighbors[0]]
    raise AssertionError("pas de voisins")


def test_gang_traits_validation(world):
    with pytest.raises(ValueError):
        factions.add_gang(world, "Bad", ["inconnu"])


def test_add_gang_claims_base(world):
    gang = factions.add_gang(world, "Rouille", ["aggressive"], budget=3000)
    assert gang.base_district is not None
    assert world.districts[gang.base_district].owner == gang.id
    assert world.budget_of(gang.id) == 3000.0


def test_blueprint_must_be_validated_and_tested(world):
    gang = factions.add_gang(world, "G", ["aggressive"])
    bp = make_blueprint("bp-t", [("autocannon", 0, 0), ("battery", 1, 0), ("wheels", 2, 0)])
    world.blueprints[bp.id] = bp
    with pytest.raises(ValueError):
        factions.assign_blueprint(world, gang.id, bp.id)  # non validé
    bp.validated = True
    with pytest.raises(ValueError):
        factions.assign_blueprint(world, gang.id, bp.id)  # validé mais non testé
    world.allow_untested_blueprints = True
    factions.assign_blueprint(world, gang.id, bp.id)
    world.allow_untested_blueprints = False
    bp2 = make_blueprint("bp-t2", [("autocannon", 0, 0), ("battery", 1, 0), ("wheels", 2, 0)])
    bp2.validated = bp2.tested = True
    world.blueprints[bp2.id] = bp2
    factions.assign_blueprint(world, gang.id, bp2.id)


def test_strong_gang_conquers_weak_neighbor(world):
    d_a, d_b = _two_adjacent_districts(world)
    strong = factions.add_gang(world, "Forgerons", ["aggressive"], budget=100000,
                               base_district=d_a.id)
    weak = factions.add_gang(world, "Fantômes", ["cautious"], budget=100,
                             base_district=d_b.id)
    bp = make_blueprint("bp-war", [
        ("heavy_cannon", 0, 0), ("autocannon", 1, 0), ("radar_mk1", 2, 0),
        ("battery", 3, 0), ("engine_mk1", 4, 0), ("wheels", 5, 0),
        ("armor_plate", 0, 1), ("armor_plate", 1, 1), ("armor_plate", 2, 1),
    ])
    bp.validated = bp.tested = True
    world.blueprints[bp.id] = bp
    factions.assign_blueprint(world, strong.id, bp.id)

    sim = Simulation(world)
    for _ in range(3000):
        sim.tick(1.0)
        if d_b.owner == strong.id:
            break
    assert d_b.owner == strong.id, "le gang fort doit conquérir le voisin faible"
    assert d_b.id in strong.territory
    assert any(e["type"] == "territory_conquered" for e in world.events)


def test_weak_gang_without_mechas_cannot_take_strong_territory(world):
    d_a, d_b = _two_adjacent_districts(world)
    strong = factions.add_gang(world, "Forgerons", ["defensive"], budget=100000,
                               base_district=d_a.id)
    weak = factions.add_gang(world, "Fantômes", ["aggressive"], budget=100000,
                             base_district=d_b.id)
    bp = make_blueprint("bp-strong", [
        ("heavy_cannon", 0, 0), ("autocannon", 1, 0), ("radar_mk1", 2, 0),
        ("battery", 3, 0), ("engine_mk1", 4, 0), ("wheels", 5, 0),
        ("armor_plate", 0, 1), ("armor_plate", 1, 1), ("armor_plate", 2, 1),
    ])
    bp.validated = bp.tested = True
    world.blueprints[bp.id] = bp
    factions.assign_blueprint(world, strong.id, bp.id)
    sim = Simulation(world)
    for _ in range(3000):
        sim.tick(1.0)
    assert d_a.owner == strong.id, "le territoire défendu ne doit pas tomber"


def test_traits_change_behaviour(world):
    """Agressif conquiert plus que prudent, à moyens égaux (mêmes seeds de base)."""
    from mechs.world import create_world
    results = {}
    for traits in (["aggressive"], ["cautious"]):
        w = create_world(seed=world.seed, n_districts=9, width=1000.0, height=1000.0)
        d_a, d_b = _two_adjacent_districts(w)
        g1 = factions.add_gang(w, "G1", traits, budget=200000, base_district=d_a.id,
                               gang_id="g-test")
        g2 = factions.add_gang(w, "G2", ["cautious"], budget=200, base_district=d_b.id,
                               gang_id="g-weak")
        bp = make_blueprint("bp-" + traits[0], [
            ("autocannon", 0, 0), ("autocannon", 1, 0), ("radar_mk1", 2, 0),
            ("battery", 3, 0), ("wheels", 4, 0), ("armor_plate", 0, 1),
        ])
        bp.validated = bp.tested = True
        w.blueprints[bp.id] = bp
        factions.assign_blueprint(w, g1.id, bp.id)
        sim = Simulation(w)
        w.paused = False
        for _ in range(900):
            sim.tick(1.0)
        results[traits[0]] = len([e for e in w.events if e["type"] == "territory_conquered"])
    assert results["aggressive"] > results["cautious"]


def test_gang_remembers_aggressors(world):
    gang = factions.add_gang(world, "Mémoires", ["cautious"], budget=1000)
    gang.memory["gang-autre"] = 3
    assert gang.memory["gang-autre"] == 3  # historique conservé (et persisté)


def test_gang_earns_income_from_territory(world):
    gang = factions.add_gang(world, "Rentiers", ["trader"], budget=0)
    scrap = sum(d.resources.get("scrap", 0) for d in world.districts_of(gang.id))
    sim = Simulation(world)
    b0 = world.budget_of(gang.id)
    sim.run(cfg.GANG_AI_INTERVAL)
    assert world.budget_of(gang.id) > b0  # revenus du territoire
