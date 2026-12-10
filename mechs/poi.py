"""Points de récupération (POI) : exploitation, épuisement, reconstitution.

Les stocks sont réellement suivis : une exploitation prélève une quantité
limitée, un POI vide est marqué épuisé, puis se reconstitue lentement jusqu'à
sa capacité d'origine. Gangs et joueur se disputent ces stocks.
"""

from __future__ import annotations

import random

from . import catalog as cat
from . import config as cfg
from .mecha import PartInstance, new_uid

COMPONENT_POOL = ("autocannon", "machinegun", "armor_plate", "structure_block",
                  "wheels", "radar_mk1", "battery")


def ensure_capacity(poi: dict) -> None:
    if "capacity" not in poi:
        poi["capacity"] = dict(poi.get("stock", {}))


def loot_value(district) -> float:
    """Richesse d'un quartier en POI : utilisée pour prioriser les cibles."""
    total = 0.0
    for p in district.pois:
        s = p.get("stock", {})
        total += s.get("scrap", 0) + s.get("components", 0) * 15
    return total


def harvest(world, district, poi: dict, owner: str, rng: random.Random | None = None) -> dict | None:
    """Prélève une quantité limitée du stock d'un POI. None si rien à prendre."""
    ensure_capacity(poi)
    stock = poi.setdefault("stock", {})
    if poi.get("depleted") or (stock.get("scrap", 0) <= 0 and stock.get("components", 0) <= 0):
        return None
    scrap = min(stock.get("scrap", 0), cfg.POI_HARVEST_SCRAP)
    comps = min(stock.get("components", 0), cfg.POI_HARVEST_COMPONENTS)
    stock["scrap"] = stock.get("scrap", 0) - scrap
    stock["components"] = stock.get("components", 0) - comps
    credits = scrap * cfg.SCRAP_CREDIT_VALUE
    parts: list[str] = []
    inv = world.inventory(owner)
    rng = rng or random.Random()
    for _ in range(comps):
        def_id = rng.choice(COMPONENT_POOL)
        d = cat.get(def_id)
        inv.append(PartInstance(uid=new_uid(), def_id=def_id, hp=d.hp))
        parts.append(def_id)
    world.earn(owner, credits)
    if stock["scrap"] <= 0 and stock["components"] <= 0:
        poi["depleted"] = True
    world.append_event("poi_harvested", district=district.id, by=owner,
                       credits=credits, parts=len(parts))
    return {"credits": credits, "parts": parts, "stock": dict(stock)}


def regen_tick(world) -> int:
    """Reconstitution lente des POI épuisés ou entamés. Retourne le nombre réactivés."""
    reactivated = 0
    for d in world.districts.values():
        for poi in d.pois:
            ensure_capacity(poi)
            stock, cap = poi["stock"], poi["capacity"]
            was_depleted = poi.get("depleted", False)
            stock["scrap"] = min(cap.get("scrap", 0),
                                 stock.get("scrap", 0) + cfg.POI_REGEN_SCRAP)
            stock["components"] = min(cap.get("components", 0),
                                      stock.get("components", 0) + cfg.POI_REGEN_COMPONENTS)
            if was_depleted and (stock["scrap"] > 0 or stock["components"] > 0):
                poi["depleted"] = False
                reactivated += 1
                world.append_event("poi_regenerated", district=d.id)
    return reactivated
