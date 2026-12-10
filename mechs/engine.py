"""Moteur de simulation : ticks, LOD détaillé/abstrait, événements, reprise.

- Près du joueur (world.focus) : simulation détaillée (déplacements, projectiles,
  dégâts par composant, détection).
- Loin du joueur : pas de déplacement espacés, rencontres par probabilités,
  combats abstraits dont le résultat est enregistré définitivement.
- Le passage d'un mode à l'autre préserve tous les états : un combat abstrait
  jamais relancé, une épave garde son TTL, les pièces gardent leur état.
"""

from __future__ import annotations

import math
import random

from . import combat, config as cfg, economy, factions, missions, poi
from .combat import UnitState, build_units, battle_over
from .world import World


class Simulation:
    def __init__(self, world: World):
        self.world = world

    def _rng(self, purpose: str) -> random.Random:
        return random.Random(f"{self.world.seed}:{self.world.tick_count}:{purpose}")

    # ------------------------------------------------------------------
    def tick(self, dt: float = 1.0) -> None:
        w = self.world
        if w.paused:
            return
        w.tick_count += 1
        w.time += dt
        rng = self._rng("tick")

        # épaves : TTL strict de 60 s
        for wid in list(w.wrecks):
            if w.wrecks[wid]["expires_at"] <= w.time:
                del w.wrecks[wid]
                w.append_event("wreck_expired", wreck=wid)

        # enchères arrivées à échéance
        for aid in list(w.auctions):
            a = w.auctions[aid]
            if not a.closed and w.time >= a.ends_at:
                economy.close_auction(w, aid, w.time)

        # marché
        if w.tick_count % cfg.MARKET_DRIFT_INTERVAL == 0:
            w.market.tick()

        # reconstitution lente des points de récupération
        if w.tick_count % cfg.POI_REGEN_INTERVAL == 0:
            poi.regen_tick(w)

        # simulation détaillée autour du joueur
        if w.focus is not None:
            self._detailed_near_focus(rng, dt)

        # zones éloignées : déplacements pas à pas puis rencontres abstraites
        if w.tick_count % cfg.FAR_MOVE_INTERVAL == 0:
            self._far_movement(self._rng("move"))
        if w.tick_count % cfg.FAR_ENCOUNTER_INTERVAL == 0:
            self._far_encounters(self._rng("encounter"))

        # IA des gangs
        if w.tick_count % cfg.GANG_AI_INTERVAL == 0:
            for gang in list(w.gangs.values()):
                factions.gang_tick(w, gang, self._rng(f"gang:{gang.id}"), w.time)
            missions.generate_missions(w, self._rng("missions"))

        # missions d'exploration (le focus joueur entre dans le quartier)
        if w.focus is not None:
            missions.notify_explore(w)

    # ------------------------------------------------------------------
    def _near_focus(self) -> list:
        w = self.world
        if w.focus is None:
            return []
        out = []
        for m in w.mechas.values():
            if m.destroyed:
                continue
            dist = math.hypot(m.pos[0] - w.focus["x"], m.pos[1] - w.focus["y"])
            if dist <= cfg.DETAILED_RADIUS:
                out.append(m)
        return out

    def _detailed_near_focus(self, rng, dt: float) -> None:
        w = self.world
        near = self._near_focus()
        if len(near) < 2:
            return
        owners = {m.owner for m in near}
        if len(owners) < 2:
            return
        units = build_units(w, [m.id for m in near], lambda mid: w.mechas[mid].owner, w.time)
        combat.detailed_step(w, units, rng, dt, w.time)
        over = battle_over(units, w)
        if over:
            w.append_event("battle_over_near_focus", winner=over)

    # ------------------------------------------------------------------
    def _far_movement(self, rng) -> None:
        w = self.world
        for m in w.mechas.values():
            if m.destroyed or m.district is None:
                continue
            s = m.stats()
            if s["speed"] <= 0:
                continue
            d = w.districts.get(m.district)
            if d is None or not d.polygon:
                continue
            # patrouille : waypoint aléatoire dans l'emprise du quartier
            if rng.random() < 0.5:
                rt = w.runtime.setdefault(m.id, {"cooldowns": {}, "detected": set()})
                rt.setdefault("waypoint", None)
                xs = [p[0] for p in d.polygon]
                ys = [p[1] for p in d.polygon]
                rt["waypoint"] = [rng.uniform(min(xs), max(xs)), rng.uniform(min(ys), max(ys))]
            rt = w.runtime.get(m.id, {})
            wp = rt.get("waypoint")
            if wp is None:
                continue
            dist = math.hypot(wp[0] - m.pos[0], wp[1] - m.pos[1])
            step = s["speed"] * cfg.FAR_MOVE_INTERVAL * 0.5
            if dist <= step:
                m.pos = (round(wp[0], 2), round(wp[1], 2))
                rt["waypoint"] = None
            else:
                nx = m.pos[0] + (wp[0] - m.pos[0]) / dist * step
                ny = m.pos[1] + (wp[1] - m.pos[1]) / dist * step
                m.pos = (round(nx, 2), round(ny, 2))

    # ------------------------------------------------------------------
    def _far_encounters(self, rng) -> None:
        """Rencontres abstraites : un combat par quartier hostile, un seul résultat."""
        w = self.world
        by_district: dict[str, list] = {}
        for m in w.mechas.values():
            if m.destroyed or m.district is None:
                continue
            by_district.setdefault(m.district, []).append(m)
        for did, mechas in by_district.items():
            owners: dict[str, list] = {}
            for m in mechas:
                owners.setdefault(m.owner, []).append(m)
            if len(owners) < 2:
                continue
            owner_ids = sorted(owners)
            for i, a in enumerate(owner_ids):
                for b in owner_ids[i + 1:]:
                    if not self._would_engage(w, a, b):
                        continue
                    ids_a = [m.id for m in owners[a]]
                    ids_b = [m.id for m in owners[b]]
                    combat.abstract_battle(w, ids_a, ids_b, rng, w.time)
                    return  # un combat abstrait par passe

    @staticmethod
    def _would_engage(world, owner_a: str, owner_b: str) -> bool:
        for ga in world.gangs.values():
            if ga.id == owner_a and factions._hostile_to(world, ga, owner_b):
                return True
            if ga.id == owner_b and factions._hostile_to(world, ga, owner_a):
                return True
        return False

    # ------------------------------------------------------------------
    def run(self, seconds: float, dt: float = 1.0) -> int:
        n = int(seconds / dt)
        for _ in range(n):
            self.tick(dt)
        return n
