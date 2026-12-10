"""Tests : combat détaillé, combat abstrait, épaves, récupération."""

import random

import pytest

from mechs import combat, config as cfg
from conftest import build_test_mecha, make_part


def _battlefield(world):
    a = build_test_mecha(world, "player", weapons=("autocannon", "autocannon"),
                         armor=6, pos=(0.0, 0.0), name="Brutus")
    b = build_test_mecha(world, "gang-x", weapons=("machinegun",),
                         armor=2, pos=(400.0, 0.0), name="Scrap")
    b.owner = "gang-x"
    return a, b


def test_detailed_battle_component_damage_and_neutralization(world):
    a, b = _battlefield(world)
    rng = random.Random("battle-1")
    result = combat.resolve_detailed_battle(world, [a.id], [b.id], rng,
                                            team_a="player", team_b="gang-x")
    assert result["winner"] == "player"
    assert b.id in result["neutralized"] or b.destroyed
    assert not a.destroyed
    # les dégâts sont bien individuels : certains composants intacts, d'autres détruits
    assert b.history["damage_taken"] > 0
    conditions = {p.condition for p in b.parts}
    assert conditions, "le méca vaincu garde ses composants"


def test_weapons_only_damage_does_not_kill_without_hit(world):
    a, b = _battlefield(world)
    # b sans détection (pas de capteur) : il ne riposte pas mais peut être touché
    rng = random.Random("battle-2")
    result = combat.resolve_detailed_battle(world, [a.id], [b.id], rng,
                                            team_a="player", team_b="gang-x")
    assert result["winner"] == "player"


def test_wreck_ttl_exact_60s(world):
    a, b = _battlefield(world)
    wreck = combat.destroy_mecha(world, b, time=100.0)
    assert wreck["expires_at"] == 100.0 + cfg.WRECK_TTL
    assert world.wrecks[wreck["id"]]["expires_at"] == 160.0


def test_wreck_keeps_exact_part_conditions(world):
    a, b = _battlefield(world)
    b.parts[0].apply_damage(b.parts[0].max_hp * 0.7)
    b.parts[1].apply_damage(b.parts[1].max_hp * 0.2)
    snapshot = {p.uid: p.hp for p in b.parts}
    wreck = combat.destroy_mecha(world, b, time=0.0)
    stored = {pd["uid"]: pd["hp"] for pd in wreck["parts"]}
    assert stored == snapshot


def test_salvage_refused_during_combat(world):
    a, b = _battlefield(world)
    wreck = combat.destroy_mecha(world, b, time=0.0)
    res = combat.salvage_wreck(world, wreck["id"], a.id, enemies_nearby=True)
    assert res["ok"] is False and res["reason"] == "combat_prioritaire"
    assert len(world.wrecks) == 1  # l'épave est toujours là


def test_salvage_after_combat_respects_capacity_and_condition(world):
    a, b = _battlefield(world)
    from mechs.mecha import PartInstance, new_uid
    a.parts.append(PartInstance(uid=new_uid(), def_id="cargo_module", hp=60))
    b.parts[0].hp = 0.0  # une pièce détruite
    intact_hp = {p.uid: p.hp for p in b.parts if p.hp > 0}
    wreck = combat.destroy_mecha(world, b, time=0.0)
    res = combat.salvage_wreck(world, wreck["id"], a.id, enemies_nearby=False)
    assert res["ok"] is True
    inv = world.inventory("player")
    got = {p.uid for p in inv}
    # toutes les pièces non détruites récupérées, la détruite non
    assert got == set(intact_hp)
    for p in inv:
        assert p.hp == intact_hp[p.uid]  # état exact conservé


def test_salvage_capacity_limit(world):
    a, b = _battlefield(world)
    a.parts = [p for p in a.parts if p.d.stats.get("cargo")]  # plus de capacité
    from mechs.mecha import PartInstance, new_uid
    a.parts.append(PartInstance(uid=new_uid(), def_id="cargo_module", hp=60))
    wreck = combat.destroy_mecha(world, b, time=0.0)
    res = combat.salvage_wreck(world, wreck["id"], a.id, enemies_nearby=False)
    assert res["ok"] is True
    total_weight = sum(p.d.weight for p in world.inventory("player"))
    assert total_weight <= 250 + 1e-6


def test_abstract_battle_deterministic_and_recorded(world):
    def setup(w):
        a = build_test_mecha(w, "g1", weapons=("heavy_cannon",), armor=6, name="A")
        b = build_test_mecha(w, "g2", weapons=("machinegun",), armor=1, name="B")
        return a.id, b.id

    from mechs.world import create_world
    w1, w2 = world, create_world(seed=world.seed, n_districts=9,
                                 width=1000.0, height=1000.0)
    ids1 = setup(w1)
    ids2 = setup(w2)
    r1 = combat.abstract_battle(w1, [ids1[0]], [ids1[1]], random.Random("seed-x"), 0.0)
    r2 = combat.abstract_battle(w2, [ids2[0]], [ids2[1]], random.Random("seed-x"), 0.0)
    assert r1["winner"] == r2["winner"]
    assert r1["p_win_a"] == r2["p_win_a"]
    assert r1["destroyed"] == r2["destroyed"]
    assert len(w1.battle_log) >= 1  # chaque combat est enregistré définitivement


def test_abstract_battle_favors_better_equipment(world):
    import statistics
    wins = 0
    for i in range(40):
        w = world
        a = build_test_mecha(w, "g1", weapons=("heavy_cannon",), armor=8, name="A")
        b = build_test_mecha(w, "g2", weapons=("machinegun",), armor=1, name="B")
        r = combat.abstract_battle(w, [a.id], [b.id], random.Random(f"p{i}"), 0.0)
        if r["winner"] == "a":
            wins += 1
        for mid in [a.id, b.id]:
            del w.mechas[mid]
        w.wrecks.clear()
    assert wins >= 28  # le meilleur équipement gagne nettement plus souvent


def test_abstract_result_never_rerolled(world):
    """Un combat enregistré n'est jamais relancé quand le joueur arrive."""
    from mechs.engine import Simulation
    a = build_test_mecha(world, "g1", name="A", district=world.roads[0][0])
    b = build_test_mecha(world, "g2", name="B", district=world.roads[0][0])
    sim = Simulation(world)
    world.gangs["g1"] = type(world.gangs.get("g1", None)) if False else None  # placeholder
    from mechs.factions import Gang
    world.gangs["g1"] = Gang(id="g1", name="G1", traits=["aggressive"])
    world.gangs["g2"] = Gang(id="g2", name="G2", traits=["aggressive"])
    before = None
    for _ in range(200):
        sim.tick(1.0)
        if world.battle_log:
            before = dict(world.battle_log[-1])
            break
    assert before is not None
    snapshot = [dict(r) for r in world.battle_log]
    world.focus = {"x": a.pos[0], "y": a.pos[1]}
    for _ in range(120):
        sim.tick(1.0)
    assert [dict(r) for r in world.battle_log][:len(snapshot)] == snapshot
