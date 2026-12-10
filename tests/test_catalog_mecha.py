"""Tests : catalogue, pièces physiques, plans, construction, statistiques."""

from mechs import catalog as cat
from mechs.mecha import (Blueprint, BuildError, InsufficientParts, Mecha,
                         PartInstance, new_uid)
from conftest import make_part, make_blueprint


def test_catalog_extensible():
    n = len(cat.all_defs())
    cat.register(cat.ComponentDef(id="test_part", name="Test", category="special", price=1))
    assert len(cat.all_defs()) == n + 1
    assert cat.get("test_part").price == 1
    cat.reset_catalog()
    cat.load_initial_catalog()


def test_condition_efficiency():
    d = cat.get("autocannon")
    p = PartInstance(uid="p1", def_id="autocannon", hp=d.hp)
    assert p.condition == "intact" and p.efficiency == 1.0
    p.apply_damage(d.hp * 0.5)
    assert p.condition == "damaged" and p.efficiency == 0.5
    p.apply_damage(d.hp)
    assert p.condition == "destroyed" and p.efficiency == 0.0


def test_damaged_part_does_not_heal_by_unmounting(world):
    d = cat.get("engine_mk1")
    p = PartInstance(uid="e1", def_id="engine_mk1", hp=d.hp * 0.5)
    world.inventory("player").append(p)
    bp = make_blueprint("bp-e", [("engine_mk1", 0, 0)])
    m = bp.build(world.inventory("player"), mecha_id="m1", name="M", owner="player")
    assert m.parts[0].condition == "damaged"
    removed = m.remove_part(p.uid)
    assert removed.condition == "damaged"  # pas de restauration au démontage


def test_blueprint_vs_physical_parts(world):
    inv = world.inventory("player")
    for _ in range(2):
        inv.append(make_part("engine_mk1"))
    bp = make_blueprint("bp-2e", [("engine_mk1", 0, 0), ("engine_mk1", 1, 0)])
    m1 = bp.build(inv, mecha_id="m1", name="M1", owner="player")
    assert len(inv) == 0  # les deux moteurs physiques sont consommés
    m2 = bp.build(inv, mecha_id="m2", name="M2", owner="player") if False else None
    import pytest
    with pytest.raises(InsufficientParts):
        bp.build(inv, mecha_id="m2", name="M2", owner="player")


def test_part_belongs_to_one_mecha(world):
    inv = world.inventory("player")
    inv.append(make_part("autocannon"))
    p = inv[0]
    bp = make_blueprint("bp-w", [("autocannon", 0, 0)])
    m1 = bp.build(inv, mecha_id="m1", name="M1", owner="player")
    assert p.mounted_on == m1.id
    import pytest
    with pytest.raises(BuildError):
        m2 = Mecha(id="m2", name="M2", owner="player")
        m2.place(p, 0, 0)


def test_placement_validation():
    bp = Blueprint(id="bp-bad", name="B", grid_w=4, grid_h=4,
                   layout=[{"def_id": "reactor", "x": 3, "y": 0}])
    import pytest
    with pytest.raises(BuildError):
        bp.validate()  # reactor 2x1 déborde
    bp2 = Blueprint(id="bp-bad2", name="B", grid_w=4, grid_h=4,
                    layout=[{"def_id": "armor_plate", "x": 0, "y": 0},
                            {"def_id": "armor_plate", "x": 0, "y": 0}])
    with pytest.raises(BuildError):
        bp2.validate()


def test_stats_underpowered_and_speed(world):
    layout = [("autocannon", 0, 0), ("battery", 1, 0), ("wheels", 2, 0)]
    bp = make_blueprint("bp-s", layout)
    pool = [make_part(d) for d, _, _ in layout]
    m = bp.build(pool, mecha_id="m1", name="M", owner="player")
    s = m.stats()
    assert not s["underpowered"] and s["speed"] > 0
    # surconsommation : deux canons sans assez d'énergie
    layout2 = [("autocannon", 0, 0), ("autocannon", 1, 0), ("battery", 2, 0),
               ("wheels", 3, 0), ("artillery", 4, 0), ("engine_mk1", 4, 1)]
    bp2 = make_blueprint("bp-s2", layout2)
    pool2 = [make_part(d) for d, _, _ in layout2]
    m2 = bp2.build(pool2, mecha_id="m2", name="M2", owner="player")
    assert m2.stats()["underpowered"]


def test_neutralized_rule(world):
    m = world.mechas.get("x")  # placeholder
    from conftest import build_test_mecha
    m = build_test_mecha(world, "player")
    assert not m.is_neutralized()
    for p in m.functional_weapons():
        p.hp = 0.0
    assert m.is_neutralized()


def test_mecha_history_and_value(world):
    from conftest import build_test_mecha
    m = build_test_mecha(world, "player")
    v0 = m.estimated_value()
    assert v0 > 0
    m.record_battle(win=True, kills=1, dmg_dealt=50, dmg_taken=10)
    m.record_battle(win=False, dmg_taken=30)
    assert m.history["battles"] == 2 and m.history["wins"] == 1 and m.history["losses"] == 1
    m.parts[0].apply_damage(m.parts[0].max_hp * 0.5)
    assert m.estimated_value() < v0  # la valeur chute avec l'état
