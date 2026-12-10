"""Tests : missions du joueur (chasse, récupération, exploration)."""

import pytest

from mechs import combat, missions
from mechs.engine import Simulation
from mechs.factions import add_gang
from conftest import build_test_mecha, make_part


def _open(world, mtype):
    return [m for m in world.missions.values() if m.mtype == mtype and m.status == "open"]


def test_generate_missions(world):
    rng = __import__("random").Random("missions")
    for _ in range(50):
        missions.generate_missions(world, rng)
    assert world.missions, "des missions doivent apparaître"
    assert all(m.mtype in missions.MISSION_TYPES for m in world.missions.values())
    assert all(m.reward > 0 for m in world.missions.values())


def test_hunt_mission_completed_by_kill(world):
    gang = add_gang(world, "Proies", ["cautious"], budget=100)
    d = world.districts[gang.base_district]
    m = missions.Mission(id="m-hunt", mtype="hunt", district=d.id, reward=500,
                         target_gang=gang.id)
    world.missions[m.id] = m
    missions.accept_mission(world, "m-hunt", "player")
    victim = build_test_mecha(world, gang.id, district=d.id, name="Proie")
    combat.destroy_mecha(world, victim, time=0.0, killer="player")
    assert world.missions["m-hunt"].status == "done"
    assert world.budget_of("player") == 5000.0 + 500.0


def test_kill_hurts_reputation(world):
    gang = add_gang(world, "Rancuniers", ["cautious"], budget=100)
    victim = build_test_mecha(world, gang.id, name="V")
    combat.destroy_mecha(world, victim, time=0.0, killer="player")
    assert world.player_reputation[gang.id] == -1
    # un autre gang hostile au-delà de -2 attaquera le joueur
    assert not factions_hostile(world, gang.id)


def factions_hostile(world, gang_id):
    from mechs.factions import _hostile_to
    return _hostile_to(world, world.gangs[gang_id], "player")


def test_salvage_mission_completed(world):
    d = next(iter(world.districts.values()))
    m = missions.Mission(id="m-sal", mtype="salvage", district=d.id, reward=300)
    world.missions[m.id] = m
    missions.accept_mission(world, "m-sal", "player")
    victim = build_test_mecha(world, "g-x", district=d.id, name="Épave")
    victim.parts.append(make_part("cargo_module"))
    from mechs.mecha import PartInstance, new_uid
    salvager = build_test_mecha(world, "player", district=d.id)
    salvager.parts.append(PartInstance(uid=new_uid(), def_id="cargo_module", hp=60))
    wreck = combat.destroy_mecha(world, victim, time=0.0)
    res = combat.salvage_wreck(world, wreck["id"], salvager.id, enemies_nearby=False)
    assert res["ok"] is True
    assert world.missions["m-sal"].status == "done"


def test_explore_mission_completed_via_focus(world):
    d = next(iter(world.districts.values()))
    m = missions.Mission(id="m-exp", mtype="explore", district=d.id, reward=200)
    world.missions[m.id] = m
    missions.accept_mission(world, "m-exp", "player")
    world.focus = {"x": d.polygon[0][0], "y": d.polygon[0][1], "district": d.id}
    Simulation(world).tick(1.0)
    assert world.missions["m-exp"].status == "done"


def test_mission_cannot_be_accepted_twice(world):
    d = next(iter(world.districts.values()))
    m = missions.Mission(id="m-x", mtype="explore", district=d.id, reward=100)
    world.missions[m.id] = m
    missions.accept_mission(world, "m-x", "player")
    with pytest.raises(ValueError):
        missions.accept_mission(world, "m-x", "player")


def test_missions_persist(world):
    from mechs import persistence
    import os
    d = next(iter(world.districts.values()))
    m = missions.Mission(id="m-p", mtype="explore", district=d.id, reward=100)
    world.missions[m.id] = m
    path = os.path.join(os.path.dirname(__file__), "tmp_missions.json")
    persistence.save_to_file(world, path)
    w2 = persistence.load_from_file(path)
    assert w2.missions["m-p"].reward == 100
    os.unlink(path)
