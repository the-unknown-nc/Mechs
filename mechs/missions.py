"""Missions pour le joueur nomade : chasse, récupération, exploration.

Les missions apparaissent dans les quartiers à points d'intérêt, sont
acceptées via l'API, et se complètent par les événements réels du monde :
destruction d'un méca du gang ciblé, récupération d'une épave, visite
d'un quartier. Récompense crédité au joueur à la complétion.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field

from . import config as cfg

MISSION_TYPES = ("hunt", "salvage", "explore")


@dataclass
class Mission:
    id: str
    mtype: str                      # hunt | salvage | explore
    district: str
    reward: float
    target_gang: str | None = None
    status: str = "open"            # open | active | done
    accepted_by: str | None = None
    progress: int = 0
    required: int = 1

    def to_dict(self) -> dict:
        return {"id": self.id, "mtype": self.mtype, "district": self.district,
                "reward": self.reward, "target_gang": self.target_gang,
                "status": self.status, "accepted_by": self.accepted_by,
                "progress": self.progress, "required": self.required}

    @classmethod
    def from_dict(cls, d: dict) -> "Mission":
        return cls(id=d["id"], mtype=d["mtype"], district=d["district"],
                   reward=d["reward"], target_gang=d.get("target_gang"),
                   status=d.get("status", "open"), accepted_by=d.get("accepted_by"),
                   progress=d.get("progress", 0), required=d.get("required", 1))


def generate_missions(world, rng) -> None:
    open_m = [m for m in world.missions.values() if m.status == "open"]
    if len(open_m) >= cfg.MISSION_MAX_OPEN or rng.random() > 0.4:
        return
    candidates = [d for d in world.districts.values() if d.pois] or list(world.districts.values())
    d = rng.choice(candidates)
    types = ["salvage", "explore"] + (["hunt"] if world.gangs else [])
    mtype = rng.choice(types)
    target_gang = rng.choice(sorted(world.gangs)) if mtype == "hunt" else None
    reward = round(cfg.MISSION_BASE_REWARD + d.danger * cfg.MISSION_DANGER_REWARD
                   + (cfg.MISSION_HUNT_BONUS if mtype == "hunt" else 0.0), 2)
    m = Mission(id=uuid.uuid4().hex[:10], mtype=mtype, district=d.id, reward=reward,
                target_gang=target_gang)
    world.missions[m.id] = m
    world.append_event("mission_offered", mission=m.id, type=mtype, district=d.id,
                       reward=reward)


def accept_mission(world, mission_id: str, who: str) -> Mission:
    m = world.missions[mission_id]
    if m.status != "open":
        raise ValueError("mission non disponible")
    m.status = "active"
    m.accepted_by = who
    world.append_event("mission_accepted", mission=m.id, by=who)
    return m


def _complete(world, m: Mission) -> None:
    m.status = "done"
    world.earn(m.accepted_by or cfg.PLAYER_ID, m.reward)
    world.append_event("mission_done", mission=m.id, type=m.mtype, reward=m.reward)


def notify_kill(world, victim_owner: str, killer_owner: str | None) -> None:
    """Un méca détruit : le joueur perd en réputation auprès du gang victime,
    et ses missions de chasse progressent."""
    if killer_owner != cfg.PLAYER_ID:
        return
    if victim_owner in world.gangs:
        world.player_reputation[victim_owner] = \
            world.player_reputation.get(victim_owner, 0) - 1
    for m in world.missions.values():
        if (m.mtype == "hunt" and m.status == "active"
                and m.target_gang == victim_owner
                and m.accepted_by == cfg.PLAYER_ID):
            m.progress += 1
            if m.progress >= m.required:
                _complete(world, m)


def notify_salvage(world, district: str | None, by_owner: str) -> None:
    if by_owner != cfg.PLAYER_ID or district is None:
        return
    for m in world.missions.values():
        if (m.mtype == "salvage" and m.status == "active"
                and m.district == district and m.accepted_by == cfg.PLAYER_ID):
            _complete(world, m)


def notify_explore(world) -> None:
    """Le focus du joueur entre dans le quartier d'une mission d'exploration."""
    focus = world.focus
    if focus is None:
        return
    d = world.districts.get(focus.get("district") or "")
    if d is None:
        return
    for m in world.missions.values():
        if (m.mtype == "explore" and m.status == "active"
                and m.district == d.id and m.accepted_by == cfg.PLAYER_ID):
            _complete(world, m)
