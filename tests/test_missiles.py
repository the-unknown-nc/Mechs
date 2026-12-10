"""Tests : missiles guidés (trajectoire pas-à-pas) et interception anti-missiles."""

import random

from mechs import combat
from mechs.factions import Gang
from conftest import build_test_mecha


def test_guided_missile_flys_and_hits(world):
    a = build_test_mecha(world, "g1", weapons=("guided_missile_pod",),
                         armor=6, pos=(0.0, 0.0), name="Lanceur")
    b = build_test_mecha(world, "g2", weapons=("machinegun",),
                         armor=2, pos=(400.0, 0.0), name="Cible")
    rng = random.Random("missiles-1")
    result = combat.resolve_detailed_battle(world, [a.id], [b.id], rng,
                                            team_a="g1", team_b="g2")
    assert result["winner"] == "g1"
    types = {e["type"] for e in world.events}
    assert "projectile_launched" in types
    assert "projectile_hit" in types  # le missile a parcouru sa trajectoire


def test_projectile_travels_step_by_step(world):
    a = build_test_mecha(world, "g1", weapons=("guided_missile_pod",),
                         armor=6, pos=(0.0, 0.0), name="Lanceur")
    b = build_test_mecha(world, "g2", weapons=("machinegun",),
                         armor=2, pos=(600.0, 0.0), name="Cible")
    from mechs.engine import Simulation
    world.gangs["g1"] = Gang(id="g1", name="G1", traits=["aggressive"])
    world.gangs["g2"] = Gang(id="g2", name="G2", traits=["aggressive"])
    sim = Simulation(world)
    world.focus = {"x": 0.0, "y": 0.0}
    positions = []
    for _ in range(40):
        sim.tick(1.0)
        projs = world.runtime.get("_projectiles", [])
        if projs:
            positions.append(projs[0]["x"])
    # le missile avance progressivement vers sa cible (pas de téléportation)
    assert positions and max(positions) > 50.0
    assert positions[0] < positions[-1] or any(p2 > p1 for p1, p2 in zip(positions, positions[1:]))


def test_aa_gun_intercepts_missiles(world):
    interceptions = 0
    for i in range(25):
        a = build_test_mecha(world, "g1", weapons=("aa_gun", "aa_gun"),
                             armor=6, pos=(0.0, 0.0), name="DCA")
        b = build_test_mecha(world, "g2", weapons=("guided_missile_pod",),
                             armor=2, pos=(300.0, 0.0), name="Artillerie")
        rng = random.Random(f"dca-{i}")
        combat.resolve_detailed_battle(world, [a.id], [b.id], rng,
                                       team_a="g1", team_b="g2")
        interceptions += len([e for e in world.events if e["type"] == "projectile_intercepted"])
        world.events.clear()
    assert interceptions >= 5  # la DCA intercepte une partie des missiles


def test_missile_target_lost_dissipates(world):
    a = build_test_mecha(world, "g1", weapons=("guided_missile_pod",),
                         armor=6, pos=(0.0, 0.0), name="Lanceur")
    b = build_test_mecha(world, "g2", weapons=("machinegun",),
                         armor=2, pos=(500.0, 0.0), name="Cible")
    combat._spawn_projectile(
        world,
        {"def_id": "guided_missile_pod", "damage": 30, "range": 650},
        a, b.id, "g1", 0.0)
    combat.destroy_mecha(world, b, time=1.0)  # la cible disparaît
    rng = random.Random("lost")
    combat.step_projectiles(world, [], rng, 1.0, 1.0)
    assert world.runtime["_projectiles"] == []  # pas de missile fantôme
