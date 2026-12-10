"""Tests : persistance, reprise après redémarrage, cohérence LOD, moteur."""

import os

import pytest

from mechs import combat, persistence
from mechs.engine import Simulation
from conftest import build_test_mecha, make_part


def _state_digest(world):
    return {
        "time": round(world.time, 6),
        "tick": world.tick_count,
        "owners": {k: v.owner for k, v in sorted(world.districts.items())},
        "budgets": {k: round(v, 4) for k, v in sorted(world.budgets.items())},
        "mechas": {k: {"pos": [round(v.pos[0], 3), round(v.pos[1], 3)],
                       "destroyed": v.destroyed,
                       "hp": [round(p.hp, 3) for p in v.parts]}
                   for k, v in sorted(world.mechas.items())},
        "wrecks": sorted(world.wrecks),
        "battle_log_len": len(world.battle_log),
        "events_len": len(world.events),
        "inventories": {k: sorted(p.uid for p in v) for k, v in sorted(world.inventories.items())},
        "market": {k: round(v, 6) for k, v in sorted(world.market.indexes.items())},
    }


def test_save_load_roundtrip(world):
    build_test_mecha(world, "player", pos=(10.0, 20.0),
                     district=next(iter(world.districts)))
    sim = Simulation(world)
    sim.run(200)
    path = os.path.join(os.path.dirname(__file__), "tmp_world.json")
    persistence.save_to_file(world, path)
    w2 = persistence.load_from_file(path)
    assert _state_digest(w2) == _state_digest(world)
    os.unlink(path)


def test_world_resumes_after_restart(world):
    build_test_mecha(world, "player", pos=(10.0, 20.0),
                     district=next(iter(world.districts)))
    sim = Simulation(world)
    sim.run(150)
    path = os.path.join(os.path.dirname(__file__), "tmp_world.json")
    persistence.save_to_file(world, path)
    w2 = persistence.load_from_file(path)
    sim2 = Simulation(w2)
    sim2.run(50)  # le monde repart exactement où il s'était arrêté
    assert w2.time == pytest.approx(world.time + 50)
    assert w2.tick_count == world.tick_count + 50
    os.unlink(path)


def test_lod_switch_preserves_states(world):
    """Un combat abstrait enregistré reste définitif quand le joueur arrive."""
    d_ids = sorted(world.districts)
    a = build_test_mecha(world, "g1", pos=(500.0, 500.0), district=d_ids[0], name="A")
    b = build_test_mecha(world, "g2", pos=(520.0, 500.0), district=d_ids[0], name="B")
    from mechs.factions import Gang
    world.gangs["g1"] = Gang(id="g1", name="G1", traits=["aggressive"])
    world.gangs["g2"] = Gang(id="g2", name="G2", traits=["aggressive"])
    sim = Simulation(world)
    sim.run(400)
    if world.battle_log:
        saved = [dict(r) for r in world.battle_log]
        hp_after = {m.id: [p.hp for p in m.parts] for m in world.mechas.values()}
        world.focus = {"x": 500.0, "y": 500.0}
        sim.run(200)
        assert [dict(r) for r in world.battle_log][:len(saved)] == saved
        for m in world.mechas.values():
            if m.id in hp_after and not m.destroyed:
                assert [p.hp for p in m.parts] == hp_after[m.id]


def test_far_units_move_without_focus(world):
    d = next(iter(world.districts.values()))
    m = build_test_mecha(world, "player", pos=(d.polygon[0][0], d.polygon[0][1]),
                         district=d.id)
    p0 = m.pos
    sim = Simulation(world)
    sim.run(300)
    assert m.pos != p0  # le monde vit sans le joueur


def test_wreck_expires_via_engine(world):
    d = next(iter(world.districts.values()))
    m = build_test_mecha(world, "player", district=d.id)
    wreck = combat.destroy_mecha(world, m, time=world.time)
    wid = wreck["id"]
    sim = Simulation(world)
    sim.run(61)
    assert wid not in world.wrecks  # 60 s exactement, disparition définitive


def test_pause_and_resume(world):
    sim = Simulation(world)
    world.paused = True
    sim.run(10)
    assert world.time == 0.0
    world.paused = False
    sim.run(10)
    assert world.time == pytest.approx(10.0)


def test_event_journal_bounded(world):
    sim = Simulation(world)
    sim.run(1500)
    assert len(world.events) <= 500
    seqs = [e["seq"] for e in world.events]
    assert seqs == sorted(seqs)
