"""Combat : simulation détaillée, combat abstrait, destruction, épaves, récupération.

Règles clés :
- les dégâts sont appliqués composant par composant, jamais sur une simple barre globale ;
- un méca sans aucune arme fonctionnelle est neutralisé (condition de victoire de base) ;
- la récupération n'est jamais prioritaire sur le combat ;
- une épave vit exactement WRECK_TTL (60 s) à compter de la destruction ;
- un combat abstrait produit un résultat définitif enregistré (jamais re-tiré).
"""

from __future__ import annotations

import math
import uuid
from dataclasses import dataclass, field

from . import catalog as cat
from . import config as cfg
from .mecha import Mecha, PartInstance, new_uid

CATEGORY_WEIGHTS = {
    "armor": 3.5, "structure": 3.0, "weapon": 2.0, "engine": 2.0, "movement": 2.0,
    "energy": 1.5, "sensor": 1.2, "comms": 1.0, "special": 1.5,
}


# ---------------------------------------------------------------- Épaves
def make_wreck(world, mecha: Mecha, time: float, killer: str | None = None) -> dict:
    """L'épave conserve l'état EXACT des composants au moment de la destruction."""
    parts = [{**p.to_dict(), "x": getattr(p, "_x", 0), "y": getattr(p, "_y", 0)}
             for p in mecha.parts]
    wreck = {
        "id": new_uid(), "mecha_id": mecha.id, "name": mecha.name, "owner": mecha.owner,
        "parts": parts, "pos": list(mecha.pos), "district": mecha.district,
        "created_at": time, "expires_at": time + cfg.WRECK_TTL, "killer": killer,
    }
    world.wrecks[wreck["id"]] = wreck
    mecha.destroyed = True
    mecha.parts = []
    world.append_event("mecha_destroyed", mecha=mecha.id, wreck=wreck["id"],
                       owner=mecha.owner, killer=killer)
    from . import missions
    missions.notify_kill(world, victim_owner=mecha.owner, killer_owner=killer)
    return wreck


def destroy_mecha(world, mecha: Mecha, time: float, killer: str | None = None) -> dict:
    if mecha.destroyed:
        return {}
    return make_wreck(world, mecha, time, killer=killer)


def salvage_wreck(world, wreck_id: str, mecha_id: str, *, enemies_nearby: bool) -> dict:
    """Récupération d'une épave. Refusée si un combat est prioritaire."""
    wreck = world.wrecks.get(wreck_id)
    if wreck is None:
        return {"ok": False, "reason": "wreck_gone"}
    if world.time >= wreck["expires_at"]:
        del world.wrecks[wreck_id]
        world.append_event("wreck_expired", wreck=wreck_id)
        return {"ok": False, "reason": "expired"}
    if enemies_nearby:
        world.append_event("salvage_refused", wreck=wreck_id, reason="combat_prioritaire")
        return {"ok": False, "reason": "combat_prioritaire"}
    m = world.mechas[mecha_id]
    capacity = m.stats()["cargo"]
    taken = []
    remaining = capacity
    for pd in sorted(wreck["parts"], key=lambda d: -d["hp"]):
        if pd["hp"] <= 0:
            continue  # les pièces détruites ne sont pas récupérables
        part = PartInstance.from_dict(pd)
        if part.d.weight > remaining:
            continue
        remaining -= part.d.weight
        part.mounted_on = None
        world.inventory(m.owner).append(part)
        taken.append(pd["uid"])
    wreck["parts"] = [pd for pd in wreck["parts"] if pd["uid"] not in taken]
    if not wreck["parts"]:
        del world.wrecks[wreck_id]
    if taken:
        world.append_event("salvage", wreck=wreck_id, by=mecha_id, parts=len(taken))
        from . import missions
        missions.notify_salvage(world, wreck.get("district"), m.owner)
    return {"ok": True, "taken": len(taken), "capacity_left": round(remaining, 1)}


# ---------------------------------------------------------------- Combat détaillé
@dataclass
class UnitState:
    """État de combat d'un méca engagé (persiste entre les ticks via world.runtime)."""
    mecha_id: str
    team: str
    x: float
    y: float
    cooldowns: dict = field(default_factory=dict)   # part_uid -> instant de tir possible
    detected: set = field(default_factory=set)      # mecha_id ennemis localisés
    neutralized: bool = False
    initial_hp: float = 0.0


def build_units(world, mecha_ids: list[str], team_of, time: float) -> list[UnitState]:
    units = []
    for mid in mecha_ids:
        m = world.mechas[mid]
        if m.destroyed:
            continue
        rt = world.runtime.setdefault(mid, {"cooldowns": {}, "detected": set()})
        units.append(UnitState(
            mecha_id=mid, team=team_of(mid), x=m.pos[0], y=m.pos[1],
            cooldowns=rt["cooldowns"], detected=rt["detected"],
            initial_hp=m.max_hp(),
        ))
    return units


def _pick_target_part(mecha: Mecha, rng) -> PartInstance:
    weights = [CATEGORY_WEIGHTS.get(p.d.category, 1.0) * p.d.w * p.d.h for p in mecha.parts]
    return rng.choices(mecha.parts, weights=weights, k=1)[0]


def _destroyed_check(world, mecha: Mecha, unit: UnitState, time: float,
                     killer: str | None = None) -> bool:
    if mecha.destroyed:
        return True
    if mecha.max_hp() > 0 and mecha.total_hp() <= cfg.DESTROYED_HP_FRACTION * unit.initial_hp:
        destroy_mecha(world, mecha, time, killer=killer)
        return True
    return False


# ---------------------------------------------------------------- Missiles guidés
def _projectiles(world) -> list[dict]:
    return world.runtime.setdefault("_projectiles", [])


def _spawn_projectile(world, weapon: dict, shooter: Mecha, target_id: str, team: str,
                      time: float) -> None:
    d = cat.get(weapon["def_id"])
    _projectiles(world).append({
        "id": new_uid(), "def_id": weapon["def_id"], "guided": bool(d.stats.get("guided")),
        "x": shooter.pos[0], "y": shooter.pos[1], "target": target_id,
        "damage": weapon["damage"], "speed": cfg.MISSILE_SPEED,
        "shooter": shooter.id, "shooter_owner": shooter.owner, "team": team,
        "antimissile": bool(d.stats.get("antimissile")),
    })
    world.append_event("projectile_launched", by=shooter.id, target=target_id,
                       weapon=weapon["def_id"])


def step_projectiles(world, units: list[UnitState], rng, dt: float, time: float) -> None:
    """Trajectoire pas-à-pas des missiles guidés + interception anti-missiles."""
    projectiles = _projectiles(world)
    unit_by_id = {u.mecha_id: u for u in units}
    # interception : les canons AA tirent sur les projectiles ennemis à portée
    for u in units:
        m = world.mechas[u.mecha_id]
        if m.destroyed or u.neutralized:
            continue
        aa_weapons = [p for p in m.parts
                      if p.d.category == "weapon" and not p.is_destroyed
                      and p.d.stats.get("antimissile")]
        if not aa_weapons:
            continue
        for proj in projectiles:
            if proj["team"] == u.team or proj.get("intercepted") or proj.get("hit"):
                continue
            dist = math.hypot(proj["x"] - u.x, proj["y"] - u.y)
            if dist > aa_weapons[0].d.stats.get("range", 0):
                continue
            if rng.random() < aa_weapons[0].d.stats.get("accuracy", 0.5) * cfg.MISSILE_INTERCEPT_FACTOR:
                proj["intercepted"] = True
                world.append_event("projectile_intercepted", by=u.mecha_id,
                                   projectile=proj["id"])
    surviving = []
    for proj in projectiles:
        if proj.get("intercepted"):
            continue
        target = world.mechas.get(proj["target"])
        if target is None or target.destroyed or not target.parts:
            continue  # cible perdue : le missile se dissipe
        t_unit = unit_by_id.get(proj["target"])
        dist = math.hypot(target.pos[0] - proj["x"], target.pos[1] - proj["y"])
        if dist <= proj["speed"] * dt:
            proj["hit"] = True
            part = _pick_target_part(target, rng)
            part.apply_damage(proj["damage"])
            shooter = world.mechas.get(proj["shooter"])
            if shooter is not None and not shooter.destroyed:
                shooter.history["damage_dealt"] += proj["damage"]
            target.history["damage_taken"] += proj["damage"]
            world.append_event("projectile_hit", target=target.id, part=part.def_id)
            if part.is_destroyed:
                world.append_event("component_destroyed", mecha=target.id, part=part.def_id)
            if t_unit is not None:
                if _destroyed_check(world, target, t_unit, time, killer=proj["shooter_owner"]):
                    if shooter is not None:
                        shooter.history["kills"] += 1
                    continue
                if target.is_neutralized() and not t_unit.neutralized:
                    t_unit.neutralized = True
                    world.append_event("mecha_neutralized", mecha=target.id)
            continue
        # guidage : le missile corrige sa trajectoire vers la cible
        dx, dy = target.pos[0] - proj["x"], target.pos[1] - proj["y"]
        norm = dist or 1.0
        step = proj["speed"] * dt
        proj["x"] = round(proj["x"] + dx / norm * step, 2)
        proj["y"] = round(proj["y"] + dy / norm * step, 2)
        surviving.append(proj)
    world.runtime["_projectiles"] = surviving


def detailed_step(world, units: list[UnitState], rng, dt: float, time: float) -> None:
    """Un tick de simulation détaillée : détection, déplacement, tirs, dégâts par composant."""
    step_projectiles(world, units, rng, dt, time)
    active = [u for u in units if not world.mechas[u.mecha_id].destroyed and not u.neutralized]
    for unit in active:
        mecha = world.mechas[unit.mecha_id]
        st = mecha.stats()
        enemies = [u for u in units
                   if u.team != unit.team and not world.mechas[u.mecha_id].destroyed]
        if not enemies:
            continue
        # détection : pas de révélation automatique, dépend des capteurs/brouilleurs
        enemy_stats = {u.mecha_id: world.mechas[u.mecha_id].stats() for u in enemies}
        for e in enemies:
            if e.mecha_id in unit.detected:
                continue
            dist = math.hypot(e.x - unit.x, e.y - unit.y)
            if dist <= 80.0:
                unit.detected.add(e.mecha_id)  # contact visuel direct
                world.append_event("detected", by=unit.mecha_id, target=e.mecha_id, visual=True)
                continue
            if dist > st["detect_range"] * max(0.4, enemy_stats[e.mecha_id]["signature"]):
                continue
            p_detect = min(1.0, (0.25 + 0.55 * st["resolution"])
                           * enemy_stats[e.mecha_id]["signature"]
                           * (1.0 - 0.5 * enemy_stats[e.mecha_id]["jamming"]))
            if rng.random() < p_detect:
                unit.detected.add(e.mecha_id)
                world.append_event("detected", by=unit.mecha_id, target=e.mecha_id)
        visible = [u for u in enemies if u.mecha_id in unit.detected
                   and not world.mechas[u.mecha_id].destroyed]
        if not visible:
            # recherche tactique : le méca inspecte les secteurs environnants
            heading = unit.cooldowns.get("_heading")
            if heading is None or rng.random() < 0.1:
                heading = rng.uniform(0, 2 * math.pi)
                unit.cooldowns["_heading"] = heading
            step = st["speed"] * dt * 0.7
            unit.x += math.cos(heading) * step
            unit.y += math.sin(heading) * step
            world.mechas[unit.mecha_id].pos = (round(unit.x, 2), round(unit.y, 2))
            continue
        target = min(visible, key=lambda u: math.hypot(u.x - unit.x, u.y - unit.y))
        dist = math.hypot(target.x - unit.x, target.y - unit.y)
        max_range = max((w["range"] for w in st["weapons"]), default=0.0)
        # déplacement : on se rapproche si hors de portée
        if max_range <= 0:
            continue
        if dist > max_range * 0.9 and st["speed"] > 0:
            step = min(st["speed"] * dt, dist - max_range * 0.5)
            dx, dy = target.x - unit.x, target.y - unit.y
            norm = math.hypot(dx, dy) or 1.0
            unit.x += dx / norm * step
            unit.y += dy / norm * step
            mecha.pos = (round(unit.x, 2), round(unit.y, 2))
        # tirs
        for w in st["weapons"]:
            if w["range"] < dist:
                continue
            ready_at = unit.cooldowns.get(w["part_uid"], 0.0)
            if time < ready_at:
                continue
            unit.cooldowns[w["part_uid"]] = time + 1.0 / max(w["rate"], 1e-6)
            if w.get("guided"):
                # missile guidé : trajectoire pas-à-pas, gérée par step_projectiles
                _spawn_projectile(world, w, mecha, target.mecha_id, unit.team, time)
                continue
            hit_chance = w["accuracy"] * (1.0 - 0.25 * dist / max(w["range"], 1.0))
            if rng.random() > hit_chance:
                continue
            t_mecha = world.mechas[target.mecha_id]
            if not t_mecha.parts:
                continue
            part = _pick_target_part(t_mecha, rng)
            applied = part.apply_damage(w["damage"])
            mecha.history["damage_dealt"] += applied
            t_mecha.history["damage_taken"] += applied
            # réaction au tir : estimation de l'origine (section 9 du cahier des charges)
            if mecha.id not in target.detected:
                p_locate = 0.35 + 0.45 * t_mecha.stats()["resolution"]
                if rng.random() < p_locate:
                    target.detected.add(mecha.id)
                    world.append_event("shot_estimated", by=t_mecha.id, origin=mecha.id)
            if part.is_destroyed:
                world.append_event("component_destroyed", mecha=t_mecha.id, part=part.def_id)
            if _destroyed_check(world, t_mecha, target, time, killer=mecha.owner):
                mecha.history["kills"] += 1
                continue
            if t_mecha.is_neutralized() and not target.neutralized:
                target.neutralized = True
                world.append_event("mecha_neutralized", mecha=t_mecha.id)


def battle_over(units: list[UnitState], world) -> str | None:
    """Retourne l'équipe vainqueur, 'draw', ou None si le combat continue."""
    teams = {u.team for u in units}
    fit = {t for t in teams if any(
        not world.mechas[u.mecha_id].destroyed and not u.neutralized
        for u in units if u.team == t)}
    if len(teams) >= 2 and len(fit) == 1:
        return next(iter(fit))
    if len(fit) == 0:
        return "draw"
    return None


def resolve_detailed_battle(world, mecha_ids_a: list[str], mecha_ids_b: list[str], rng,
                            team_a: str = "a", team_b: str = "b") -> dict:
    """Bataille détaillée autonome (Bot Workshop, tests). Résultat définitif."""
    units = build_units(world, mecha_ids_a + mecha_ids_b,
                        lambda mid: team_a if mid in mecha_ids_a else team_b, world.time)
    for u in units:
        world.mechas[u.mecha_id].history["battles"] += 1
    result = {"mode": "detailed", "time": world.time, "a": list(mecha_ids_a),
              "b": list(mecha_ids_b), "ticks": 0}
    for t in range(cfg.DETAILED_MAX_TICKS):
        detailed_step(world, units, rng, dt=1.0, time=world.time + t)
        result["ticks"] = t + 1
        over = battle_over(units, world)
        if over:
            result["winner"] = over
            break
    else:
        result["winner"] = "draw"
    winner = result["winner"]
    for u in units:
        m = world.mechas[u.mecha_id]
        if m.destroyed:
            m.history["losses"] += 1
        elif winner == "draw":
            pass
        elif u.team == winner:
            m.history["wins"] += 1
        else:
            m.history["losses"] += 1
    result["destroyed"] = [u.mecha_id for u in units if world.mechas[u.mecha_id].destroyed]
    result["neutralized"] = [u.mecha_id for u in units if u.neutralized
                             and not world.mechas[u.mecha_id].destroyed]
    world.battle_log.append(dict(result))
    world.append_event("battle_resolved", mode="detailed", winner=winner,
                       destroyed=len(result["destroyed"]))
    return result


# ---------------------------------------------------------------- Combat abstrait
def combat_power(mecha: Mecha) -> float:
    """Puissance estimée d'un méca : armes réelles, blindage, vitesse, détection."""
    s = mecha.stats()
    dps = sum(w["damage"] * w["rate"] for w in s["weapons"])
    return dps + s["total_hp"] * 0.05 + s["speed"] * 0.05 + s["detect_range"] * 0.02


def _distribute_damage(world, mecha: Mecha, amount: float, rng, time: float,
                       unit: UnitState | None = None) -> None:
    if not mecha.parts or amount <= 0:
        return
    per_part = amount / min(len(mecha.parts), 4)
    parts = rng.sample(mecha.parts, min(len(mecha.parts), 4))
    for p in parts:
        p.apply_damage(per_part)
        if _destroyed_check(world, mecha, unit or UnitState(mecha.id, "x", 0, 0,
                                                            initial_hp=mecha.max_hp()), time):
            return


def abstract_battle(world, ids_a: list[str], ids_b: list[str], rng, time: float) -> dict:
    """Combat abstrait (zones éloignées) : résultat définitif, cohérent avec l'équipement."""
    pa = sum(combat_power(world.mechas[m]) for m in ids_a if not world.mechas[m].destroyed)
    pb = sum(combat_power(world.mechas[m]) for m in ids_b if not world.mechas[m].destroyed)
    denom = max(1.0, 0.3 * (pa + pb))
    p_win_a = 1.0 / (1.0 + math.exp(-(pa - pb) / denom))
    winner = "a" if rng.random() < p_win_a else "b"
    record = {"id": uuid.uuid4().hex[:10], "mode": "abstract", "time": time,
              "a": list(ids_a), "b": list(ids_b), "winner": winner,
              "p_win_a": round(p_win_a, 4), "destroyed": [], "damaged": {}}
    losers = ids_b if winner == "a" else ids_a
    winners = ids_a if winner == "a" else ids_b
    for mid in losers:
        m = world.mechas[mid]
        if m.destroyed:
            continue
        m.history["battles"] += 1
        m.history["losses"] += 1
        killer = winners[0] if winners else None
        if rng.random() < 0.45:
            destroy_mecha(world, m, time, killer=killer)
            record["destroyed"].append(mid)
        else:
            _distribute_damage(world, m, 0.35 * m.max_hp(), rng, time)
            record["damaged"][mid] = round(1 - m.total_hp() / max(m.max_hp(), 1), 3)
    for mid in winners:
        m = world.mechas[mid]
        if m.destroyed:
            continue
        m.history["battles"] += 1
        team = "a" if mid in ids_a else "b"
        m.history["wins" if team == winner else "losses"] += 1
        if rng.random() < 0.25:
            _distribute_damage(world, m, 0.15 * m.max_hp(), rng, time)
            record["damaged"][mid] = round(1 - m.total_hp() / max(m.max_hp(), 1), 3)
    world.battle_log.append(record)
    world.append_event("battle_resolved", mode="abstract", winner=winner,
                       destroyed=len(record["destroyed"]))
    return record
