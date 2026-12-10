"""Helpers de test : construction rapide de mécas et de mondes."""

import sys
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest

from mechs import catalog as cat
from mechs.mecha import Blueprint, Mecha, PartInstance, new_uid
from mechs.world import create_world


def make_part(def_id: str, hp_fraction: float = 1.0) -> PartInstance:
    d = cat.get(def_id)
    return PartInstance(uid=new_uid(), def_id=def_id, hp=d.hp * hp_fraction)


def make_blueprint(bp_id: str, layout: list[tuple[str, int, int]], name: str = "Test",
                   grid: int = 12) -> Blueprint:
    bp = Blueprint(id=bp_id, name=name, grid_w=grid, grid_h=grid,
                   layout=[{"def_id": d, "x": x, "y": y} for d, x, y in layout])
    bp.validate()
    return bp


def build_test_mecha(world, owner: str, *, weapons=("autocannon", "autocannon"),
                     sensors=("radar_mk1",), armor=4, pos=(0.0, 0.0),
                     district=None, name="Méca") -> Mecha:
    """Méca de test : armes, capteur, énergie, mobilité, blindage."""
    layout = []
    x = 0
    for w in weapons:
        layout.append((w, x, 0))
        x += 1
    for s in sensors:
        layout.append((s, x, 0))
        x += 1
    layout.append(("battery", x, 0)); x += 1
    layout.append(("wheels", x, 0)); x += 1
    for _ in range(armor):
        layout.append(("armor_plate", x % 12, 1 + x // 12))
        x += 1
    bp = make_blueprint("bp-" + new_uid()[:6], layout)
    pool = [make_part(d) for d, _, _ in layout]
    m = bp.build(pool, mecha_id="m-" + new_uid()[:8], name=name, owner=owner)
    m.pos = pos
    m.district = district
    world.mechas[m.id] = m
    return m


@pytest.fixture
def world():
    return create_world(seed=42, n_districts=9, width=1000.0, height=1000.0)
