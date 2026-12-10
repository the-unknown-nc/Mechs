"""Gangs et factions autonomes : personnalités combinables, décisions, guerres.

Chaque gang combine plusieurs traits qui influencent réellement ses décisions.
Il mémorise ses ennemis, se défend, conquiert, récupère, commerce et construit
ses méchas à partir de plans validés (Bot Workshop) en achetant les pièces.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from . import config as cfg
from . import economy
from . import poi as poi_mod
from .combat import abstract_battle, combat_power, salvage_wreck
from .mecha import Mecha, Blueprint, new_uid

TRAITS = ("brutal", "organised", "opportunist", "defensive", "expansionist",
          "trader", "cautious", "aggressive", "scavenger")

TRAIT_MODS = {
    "aggressive":   {"attack_threshold": 0.9, "attack_prob": 0.5},
    "brutal":       {"attack_threshold": 1.0, "attack_prob": 0.4},
    "expansionist": {"attack_threshold": 0.95, "attack_prob": 0.45},
    "opportunist":  {"attack_threshold": 1.1, "attack_prob": 0.3},
    "cautious":     {"attack_threshold": 1.5, "attack_prob": 0.05},
    "defensive":    {"attack_threshold": 1.4, "attack_prob": 0.05, "garrison": True},
    "organised":    {"repair_discount": 0.9},
    "trader":       {"trade": True, "attack_prob": 0.1, "attack_threshold": 1.3},
    "scavenger":    {"salvage_bias": 1.5},
}


@dataclass
class Gang:
    id: str
    name: str
    traits: list[str]
    base_district: str | None = None
    territory: list[str] = field(default_factory=list)
    blueprint_ids: list[str] = field(default_factory=list)
    relations: dict = field(default_factory=dict)      # gang_id -> "war" | "peace" | "rival"
    memory: dict = field(default_factory=dict)         # cible -> compteur d'hostilité
    event_history: list = field(default_factory=list)

    def mods(self) -> dict:
        mods: dict = {"attack_threshold": 1.2, "attack_prob": 0.0}
        for t in self.traits:
            for k, v in TRAIT_MODS.get(t, {}).items():
                if k in ("attack_threshold",):
                    mods[k] = min(mods.get(k, 9), v)
                elif k in ("attack_prob",):
                    mods[k] = max(mods.get(k, 0), v)
                else:
                    mods[k] = v
        return mods

    def note(self, time: float, text: str) -> None:
        self.event_history.append({"time": round(time, 2), "text": text})

    def to_dict(self) -> dict:
        return {"id": self.id, "name": self.name, "traits": list(self.traits),
                "base_district": self.base_district, "territory": list(self.territory),
                "blueprint_ids": list(self.blueprint_ids), "relations": dict(self.relations),
                "memory": dict(self.memory), "event_history": list(self.event_history)}

    @classmethod
    def from_dict(cls, d: dict) -> "Gang":
        return cls(id=d["id"], name=d["name"], traits=list(d.get("traits", [])),
                   base_district=d.get("base_district"), territory=list(d.get("territory", [])),
                   blueprint_ids=list(d.get("blueprint_ids", [])),
                   relations=dict(d.get("relations", {})), memory=dict(d.get("memory", {})),
                   event_history=list(d.get("event_history", [])))


def add_gang(world, name: str, traits: list[str], budget: float = 5000.0,
             base_district: str | None = None, gang_id: str | None = None) -> Gang:
    for t in traits:
        if t not in TRAITS:
            raise ValueError(f"trait inconnu : {t}")
    if base_district is None:
        owned = {d.owner for d in world.districts.values() if d.owner}
        free = [d for d in world.districts.values() if d.owner is None and d.id not in owned]
        if not free:
            raise ValueError("aucun quartier libre pour une base")
        base = max(free, key=lambda d: d.resources.get("scrap", 0))
    else:
        base = world.districts[base_district]
    gid = gang_id or f"gang-{new_uid()[:6]}"
    gang = Gang(id=gid, name=name, traits=list(traits), base_district=base.id,
                territory=[base.id])
    base.owner = gid
    base.base = {"gang": gid, "pos": [base.polygon[0][0] if base.polygon else 0,
                                      base.polygon[0][1] if base.polygon else 0]}
    world.gangs[gid] = gang
    world.inventories.setdefault(gid, [])
    world.budgets[gid] = budget
    for other in world.gangs:
        if other != gid:
            world.gangs[other].relations.setdefault(gid, "rival")
            gang.relations.setdefault(other, "rival")
    world.append_event("gang_created", gang=gid, name=name, base=base.id)
    return gang


def assign_blueprint(world, gang_id: str, blueprint_id: str) -> None:
    bp = world.blueprints[blueprint_id]
    if not bp.validated:
        raise ValueError("plan non validé (Bot Workshop) : impossible de l'affecter")
    if not (bp.tested or world.allow_untested_blueprints):
        raise ValueError("plan non testé : utilisation par les factions interdite")
    world.gangs[gang_id].blueprint_ids.append(blueprint_id)


def _hostile_to(world, gang: Gang, other_owner: str) -> bool:
    if other_owner == cfg.PLAYER_ID:
        return world.player_reputation.get(gang.id, 0) <= -2
    rel = gang.relations.get(other_owner, "rival")
    return rel != "peace"


def _request_reinforcements(world, gang: Gang, rng, time: float) -> int:
    """Un quartier menacé (ennemis hostiles présents) appelle des renforts :
    les mécas disponibles ailleurs rejoignent le secteur menacé."""
    threatened = [d for d in world.districts_of(gang.id)
                  if any(m.owner != gang.id and _hostile_to(world, gang, m.owner)
                         for m in world.mechas_in(d.id))]
    if not threatened:
        return 0
    mods = gang.mods()
    max_send = cfg.REINFORCE_MAX_DEFENSIVE if mods.get("garrison") else cfg.REINFORCE_MAX_DEFAULT
    threatened_ids = {d.id for d in threatened}
    reserves = [m for m in world.mechas.values()
                if m.owner == gang.id and not m.destroyed
                and m.district is not None and m.district not in threatened_ids]
    sent = 0
    for d in threatened:
        for m in reserves:
            if sent >= max_send:
                return sent
            m.district = d.id
            if d.polygon:
                m.pos = (d.polygon[0][0], d.polygon[0][1])
            gang.note(time, f"renforts vers {d.name}")
            world.append_event("reinforcements_sent", gang=gang.id, to=d.id, mecha=m.id)
            sent += 1
    return sent


def gang_tick(world, gang: Gang, rng, time: float) -> None:
    """Une décision complète de gang : renforts, revenus, réparations,
    exploitation des POI, récupération, construction, expansion, commerce.
    Les traits influencent chaque choix."""
    mods = gang.mods()

    # 0. renforts vers les quartiers menacés
    _request_reinforcements(world, gang, rng, time)

    # 1. revenus du territoire
    income = cfg.GANG_BASE_INCOME
    for d in world.districts_of(gang.id):
        income += d.resources.get("scrap", 0) * cfg.GANG_SCRAP_INCOME
    world.earn(gang.id, income)

    # 1bis. exploitation des points de récupération du territoire
    for d in world.districts_of(gang.id):
        for p in d.pois:
            poi_mod.harvest(world, d, p, gang.id, rng)

    # 2. réparations
    discount = mods.get("repair_discount", 1.0)
    for m in world.mechas.values():
        if m.owner != gang.id or m.destroyed:
            continue
        missing = sum(p.max_hp - p.hp for p in m.parts if not p.is_destroyed)
        cost = missing * cfg.REPAIR_COST_PER_HP * discount
        if missing > 1.0 and world.budget_of(gang.id) >= cost:
            world.pay(gang.id, cost)
            for p in m.parts:
                p.repair(p.max_hp)
            m.history["repairs"] += cost

    # 3. récupération d'épaves dans son territoire
    if rng.random() < 0.8 * mods.get("salvage_bias", 1.0):
        for wid, wreck in list(world.wrecks.items()):
            if wreck["district"] in gang.territory and wreck["owner"] != gang.id:
                candidates = [m for m in world.mechas_in(wreck["district"])
                              if m.owner == gang.id and m.stats()["cargo"] > 0]
                if candidates:
                    enemies_nearby = any(
                        o.owner != gang.id and _hostile_to(world, gang, o.owner)
                        for o in world.mechas_in(wreck["district"]))
                    salvage_wreck(world, wid, candidates[0].id,
                                  enemies_nearby=enemies_nearby)

    # 4. construction depuis les plans validés
    for bp_id in list(gang.blueprint_ids):
        bp = world.blueprints.get(bp_id)
        if bp is None:
            continue
        from .mecha import count_parts
        inv = world.inventory(gang.id)
        need = bp.required_parts()
        missing = {k: v - count_parts(inv, k) for k, v in need.items() if v > count_parts(inv, k)}
        cost = sum(world.market.price(k) * v for k, v in missing.items())
        if missing and world.budget_of(gang.id) > cost * 1.5:
            for k, v in missing.items():
                world.market.buy(world, gang.id, k, v)
        if not any(k for k in need if count_parts(inv, k) < need[k]):
            try:
                m = bp.build(inv, mecha_id=f"m-{new_uid()[:8]}", name=f"{gang.name} #{len(gang.territory)}",
                             owner=gang.id, time=time, build_cost=cost)
                base = world.districts[gang.base_district]
                m.district = base.id
                m.pos = (base.polygon[0][0] if base.polygon else 0.0,
                         base.polygon[0][1] if base.polygon else 0.0)
                world.mechas[m.id] = m
                gang.note(time, f"construit {m.name} depuis {bp_id}")
                world.append_event("mecha_built", gang=gang.id, mecha=m.id, blueprint=bp_id)
            except Exception:
                pass

    # 5. expansion militaire
    if rng.random() < mods["attack_prob"]:
        my_units = [m for m in world.mechas.values()
                    if m.owner == gang.id and not m.destroyed]
        if my_units:
            keep_home = 1 if mods.get("garrison") else 0
            attackers = sorted(my_units, key=combat_power, reverse=True)
            preferred = [t for t, n in gang.memory.items() if n >= 2]
            targets = []
            for d in world.districts_of(gang.id):
                for nid in d.neighbors:
                    nd = world.districts[nid]
                    if nd.owner == gang.id:
                        continue
                    if nd.owner is not None and not _hostile_to(world, gang, nd.owner):
                        continue
                    targets.append(nd)
            targets.sort(key=lambda d: (0 if d.owner in preferred else 1,
                                        -poi_mod.loot_value(d), d.danger))
            for nd in targets:
                force = attackers[:max(len(attackers) - keep_home, 1)]
                defenders = [m for m in world.mechas_in(nd.id)
                             if m.owner != gang.id and not m.destroyed
                             and (_hostile_to(world, gang, m.owner) or m.owner == nd.owner)]
                my_power = sum(combat_power(m) for m in force)
                def_power = sum(combat_power(m) for m in defenders) + 5.0
                if my_power <= 0:
                    break
                if def_power <= 5.0 and nd.owner is None:
                    # quartier neutre sans défense : annexion directe
                    _conquer(world, gang, nd, time, contested=False)
                    break
                if my_power / max(def_power, 1.0) >= mods["attack_threshold"]:
                    def_ids = [m.id for m in defenders] or ["none"]
                    atk_ids = [m.id for m in force]
                    if defenders:
                        record = abstract_battle(world, atk_ids, def_ids, rng, time)
                        if record["winner"] == "a" and not world.mechas_in(nd.id):
                            _conquer(world, gang, nd, time, contested=True)
                        elif nd.owner and nd.owner != cfg.PLAYER_ID:
                            world.gangs[nd.owner].memory[gang.id] = \
                                world.gangs[nd.owner].memory.get(gang.id, 0) + 1
                    else:
                        _conquer(world, gang, nd, time, contested=False)
                    break

    # 6. commerce : vendre le surplus
    if mods.get("trade"):
        inv = world.inventory(gang.id)
        counts: dict[str, list[str]] = {}
        for p in inv:
            if p.mounted_on is None and not p.is_destroyed:
                counts.setdefault(p.def_id, []).append(p.uid)
        surplus = [uid for uids in counts.values() for uid in uids[4:]]
        if surplus:
            world.market.sell(world, gang.id, surplus[:6])


def _conquer(world, gang: Gang, district, time: float, *, contested: bool) -> None:
    old = district.owner
    district.owner = gang.id
    if old and old in world.gangs and district.id in world.gangs[old].territory:
        world.gangs[old].territory.remove(district.id)
    if district.id not in gang.territory:
        gang.territory.append(district.id)
    gang.note(time, f"conquiert {district.name}" + (f" (pris à {old})" if old else ""))
    world.append_event("territory_conquered", district=district.id, by=gang.id,
                       from_owner=old, contested=contested)
    if old and old != cfg.PLAYER_ID and old in world.gangs:
        world.gangs[old].memory[gang.id] = world.gangs[old].memory.get(gang.id, 0) + 1
