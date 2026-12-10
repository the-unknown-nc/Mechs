"""Administration du monde : génération aléatoire sélective, duplication,
réinitialisation contrôlée, simulation de test, prévisualisation.

Toutes les regénérations sont seedées et indépendantes : on peut regénérer
un seul aspect (terrain, POI, ressources, gangs, territoires, bases, quartiers)
sans toucher aux autres.
"""

from __future__ import annotations

import random

from . import config as cfg
from .engine import Simulation
from .mecha import new_uid
from .world import World, generate_districts, TERRAINS, TERRAIN_RESOURCES, POI_TYPES


def regenerate(world: World, what: str, seed: int | None = None) -> World:
    """Regénère uniquement l'aspect demandé. `what` ∈ _REGEN_WHAT."""
    if what not in _REGEN_WHAT:
        raise ValueError(f"regénération inconnue : {what} (permis : {sorted(_REGEN_WHAT)})")
    base_seed = seed if seed is not None else world.seed
    rng = random.Random(f"regen:{what}:{base_seed}:{int(world.time)}:{world.tick_count}")
    _REGEN_WHAT[what](world, rng)
    world.append_event("world_regenerated", what=what, seed=base_seed)
    return world


def _reroll_terrain(world: World, rng) -> None:
    for d in world.districts.values():
        d.terrain = rng.choices(TERRAINS, weights=[3, 3, 2, 2, 3, 2, 2, 2], k=1)[0]
        _reroll_resources_of(d, rng)


def _reroll_resources_of(d, rng) -> None:
    res = dict(TERRAIN_RESOURCES[d.terrain])
    res["scrap"] = int(res["scrap"] * rng.uniform(0.7, 1.4))
    res["components"] = int(res["components"] * rng.uniform(0.5, 1.8))
    d.resources = res


def _reroll_resources(world: World, rng) -> None:
    for d in world.districts.values():
        _reroll_resources_of(d, rng)


def _reroll_pois(world: World, rng) -> None:
    for d in world.districts.values():
        d.pois = []
        for _ in range(rng.randint(0, 3)):
            d.pois.append({
                "type": rng.choice(POI_TYPES),
                "pos": [round(rng.uniform(0, world.width), 1),
                        round(rng.uniform(0, world.height), 1)],
                "stock": {"scrap": rng.randint(5, 40), "components": rng.randint(0, 6)},
                "depleted": False,
            })


def _reroll_districts(world: World, rng) -> None:
    """Regénération complète de la carte ; gangs et mécas sont replacés."""
    new_seed = rng.randrange(0, 2**31)
    districts, roads = generate_districts(new_seed, world.width, world.height,
                                          len(world.districts))
    old_ids = sorted(world.districts)
    new_ids = sorted(districts)
    mapping = dict(zip(old_ids, new_ids))
    for gang in world.gangs.values():
        gang.territory = []
    for mecha in world.mechas.values():
        mecha.district = mapping.get(mecha.district)
    for gang in world.gangs.values():
        if gang.base_district in mapping:
            gang.base_district = mapping[gang.base_district]
            gang.territory.append(gang.base_district)
            districts[gang.base_district].owner = gang.id
    world.districts = districts
    world.roads = roads
    world.wrecks.clear()
    world.focus = None
    world.initial_config = None  # la configuration validée ne correspond plus


def _reroll_gangs(world: World, rng) -> None:
    from .factions import TRAITS, add_gang
    n = len(world.gangs) or 3
    for gang in list(world.gangs.values()):
        for m in list(world.mechas.values()):
            if m.owner == gang.id:
                del world.mechas[m.id]
        world.inventories.pop(gang.id, None)
        world.budgets.pop(gang.id, None)
        for d in world.districts.values():
            if d.owner == gang.id:
                d.owner = None
            if d.base and d.base.get("gang") == gang.id:
                d.base = None
        del world.gangs[gang.id]
    names = ("Crocs", "Marteaux", "Serpents", "Vautours", "Charniers", "Braises")
    for i in range(n):
        traits = rng.sample(TRAITS, k=rng.randint(1, 3))
        add_gang(world, f"{rng.choice(names)}-{i + 1}", traits,
                 budget=round(rng.uniform(2000, 12000), 2))


def _reroll_territories(world: World, rng) -> None:
    gang_ids = sorted(world.gangs)
    for d in world.districts.values():
        if d.owner in gang_ids or d.owner is None:
            roll = rng.random()
            if roll < 0.25:
                d.owner = None
            elif roll < 0.85 and gang_ids:
                new_owner = rng.choice(gang_ids)
                d.owner = new_owner
                for gang in world.gangs.values():
                    if d.id in gang.territory and gang.id != new_owner:
                        gang.territory.remove(d.id)
                if d.id not in world.gangs[new_owner].territory:
                    world.gangs[new_owner].territory.append(d.id)


def _reroll_bases(world: World, rng) -> None:
    for gang in world.gangs.values():
        owned = world.districts_of(gang.id)
        if not owned:
            continue
        new_base = rng.choice(owned)
        gang.base_district = new_base.id
        new_base.base = {"gang": gang.id,
                         "pos": [new_base.polygon[0][0], new_base.polygon[0][1]]}


_REGEN_WHAT = {
    "terrain": _reroll_terrain,
    "resources": _reroll_resources,
    "pois": _reroll_pois,
    "districts": _reroll_districts,
    "gangs": _reroll_gangs,
    "territories": _reroll_territories,
    "bases": _reroll_bases,
}


# ---------------------------------------------------------------- mondes
def duplicate(world: World, new_id: str) -> World:
    """Copie indépendante : la dupliquée peut être simulée sans risque."""
    copy = World.from_dict(world.to_dict())
    copy.id = new_id
    return copy


def commit_config(world: World) -> None:
    """Valide la configuration actuelle comme point de retour du reset."""
    world.initial_config = world.to_dict()
    world.append_event("config_committed")


def reset_world(world: World) -> World:
    """Revient à la configuration validée sans supprimer les fichiers."""
    if world.initial_config is None:
        raise ValueError("aucune configuration validée : POST /admin/world/commit-config")
    restored = World.from_dict(world.initial_config)
    restored.initial_config = world.initial_config
    return restored


# ---------------------------------------------------------------- test
def test_simulation(world: World, days: float = 2.0, dt: float = 60.0) -> dict:
    """Simule plusieurs jours sur une COPIE : le vrai monde n'est pas modifié."""
    copy = duplicate(world, f"test-{new_uid()[:6]}")
    sim = Simulation(copy)
    ticks = int(days * 86400 / dt)
    for _ in range(ticks):
        sim.tick(dt)
    from collections import Counter
    events = Counter(e["type"] for e in copy.events)
    return {
        "days": days, "ticks": ticks,
        "battles": len(copy.battle_log),
        "conquests": [e for e in copy.events if e["type"] == "territory_conquered"][-20:],
        "territory": {gid: len(g.territory) for gid, g in copy.gangs.items()},
        "budgets": {gid: round(copy.budget_of(gid), 2) for gid in copy.gangs},
        "mechas_alive": len([m for m in copy.mechas.values() if not m.destroyed]),
        "mechas_destroyed": len([m for m in copy.mechas.values() if m.destroyed]),
        "wrecks": len(copy.wrecks),
        "events_summary": dict(events),
    }


# ---------------------------------------------------------------- preview
_PALETTE = ["#e6194b", "#3cb44b", "#4363d8", "#f58231", "#911eb4",
            "#46f0f0", "#f032e6", "#bcf60c", "#fabebe", "#008080"]


def preview(world: World) -> dict:
    """Prévisualisation : territoires colorés, gangs, bases, zones disputées."""
    gang_ids = sorted(world.gangs)
    colors = {gid: _PALETTE[i % len(_PALETTE)] for i, gid in enumerate(gang_ids)}
    colors[cfg.PLAYER_ID] = "#ffffff"
    disputed = []
    for d in world.districts.values():
        owners_around = {world.districts[n].owner for n in d.neighbors
                         if world.districts[n].owner is not None}
        if d.owner is not None:
            owners_around.add(d.owner)
        if len(owners_around) > 1:
            disputed.append({"district": d.id, "owners": sorted(o or "none" for o in owners_around)})
    return {
        "seed": world.seed,
        "districts": [{"id": d.id, "name": d.name, "terrain": d.terrain,
                       "owner": d.owner, "color": colors.get(d.owner, "#888888"),
                       "danger": d.danger, "resources": d.resources,
                       "base": d.base, "pois": len(d.pois),
                       "polygon": [list(p) for p in d.polygon]}
                      for d in world.districts.values()],
        "gangs": [{"id": g.id, "name": g.name, "traits": g.traits,
                   "color": colors[g.id], "territory": len(g.territory),
                   "budget": round(world.budget_of(g.id), 2)}
                  for g in world.gangs.values()],
        "roads": [list(r) for r in world.roads],
        "disputed": disputed,
    }
