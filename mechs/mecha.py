"""Méchas : pièces physiques, plans, construction, statistiques et historique.

Distinction fondamentale : un plan (Blueprint) ne sauvegarde que la disposition.
Les pièces physiques (PartInstance) sont des objets uniques possédant leur propre
état ; une pièce ne peut être montée que sur un seul méca à la fois, et une pièce
endommagée ne redevient jamais neuve en étant démontée.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field

from . import catalog as cat


def new_uid() -> str:
    return uuid.uuid4().hex[:12]


class BuildError(ValueError):
    pass


class InsufficientParts(BuildError):
    pass


@dataclass
class PartInstance:
    """Une pièce physique unique, avec son état réel."""

    uid: str
    def_id: str
    hp: float
    mounted_on: str | None = None

    @property
    def d(self) -> cat.ComponentDef:
        return cat.get(self.def_id)

    @property
    def max_hp(self) -> float:
        return self.d.hp

    @property
    def hp_fraction(self) -> float:
        return max(0.0, self.hp / self.d.hp)

    @property
    def condition(self) -> str:
        return cat.condition_for(self.hp_fraction)

    @property
    def efficiency(self) -> float:
        return cat.EFFICIENCY[self.condition]

    @property
    def is_destroyed(self) -> bool:
        return self.hp <= 0.0

    def apply_damage(self, dmg: float) -> float:
        applied = min(self.hp, max(0.0, dmg))
        self.hp = max(0.0, self.hp - applied)
        return applied

    def repair(self, amount: float) -> None:
        if self.is_destroyed:
            return  # une pièce détruite ne se répare pas
        self.hp = min(self.d.hp, self.hp + amount)

    def to_dict(self) -> dict:
        return {"uid": self.uid, "def_id": self.def_id, "hp": self.hp, "mounted_on": self.mounted_on}

    @classmethod
    def from_dict(cls, d: dict) -> "PartInstance":
        return cls(uid=d["uid"], def_id=d["def_id"], hp=d["hp"], mounted_on=d.get("mounted_on"))


@dataclass
class Mecha:
    id: str
    name: str
    owner: str
    grid_w: int = 12
    grid_h: int = 12
    parts: list[PartInstance] = field(default_factory=list)
    pos: tuple[float, float] = (0.0, 0.0)
    district: str | None = None
    destroyed: bool = False
    escrowed: bool = False
    history: dict = field(default_factory=lambda: {
        "created_at": 0.0, "build_cost": 0.0, "battles": 0, "wins": 0, "losses": 0,
        "kills": 0, "damage_dealt": 0.0, "damage_taken": 0.0, "repairs": 0.0,
        "components_log": [],
    })

    # ---- construction -------------------------------------------------
    def _occupancy(self) -> dict[tuple[int, int], str]:
        cells: dict[tuple[int, int], str] = {}
        for p in self.parts:
            for dx in range(p.d.w):
                for dy in range(p.d.h):
                    cells[(p._x + dx, p._y + dy)] = p.uid  # type: ignore[attr-defined]
        return cells

    def place(self, part: PartInstance, x: int, y: int) -> None:
        if part.mounted_on is not None and part.mounted_on != self.id:
            raise BuildError(f"pièce {part.uid} déjà montée sur {part.mounted_on}")
        d = part.d
        if x < 0 or y < 0 or x + d.w > self.grid_w or y + d.h > self.grid_h:
            raise BuildError(f"hors grille : {d.id} en ({x},{y})")
        occ = self._occupancy()
        for dx in range(d.w):
            for dy in range(d.h):
                if (x + dx, y + dy) in occ:
                    raise BuildError(f"chevauchement en ({x + dx},{y + dy}) avec {occ[(x + dx, y + dy)]}")
        part._x, part._y = x, y  # type: ignore[attr-defined]
        part.mounted_on = self.id
        self.parts.append(part)

    def remove_part(self, uid: str) -> PartInstance:
        for i, p in enumerate(self.parts):
            if p.uid == uid:
                part = self.parts.pop(i)
                part.mounted_on = None
                self.history["components_log"].append({"action": "remove", "part": uid, "time": 0})
                return part
        raise BuildError(f"pièce absente : {uid}")

    # ---- état ----------------------------------------------------------
    def total_hp(self) -> float:
        return sum(p.hp for p in self.parts)

    def max_hp(self) -> float:
        return sum(p.d.hp for p in self.parts)

    def is_neutralized(self) -> bool:
        """Règle de base : aucun canon fonctionnel = méca neutralisé."""
        return not any(
            p.d.category == "weapon" and not p.is_destroyed for p in self.parts
        )

    def functional_weapons(self) -> list[PartInstance]:
        return [p for p in self.parts if p.d.category == "weapon" and not p.is_destroyed]

    # ---- statistiques ---------------------------------------------------
    def stats(self) -> dict:
        mass = gen = draw = 0.0
        move_speed = detect = resolution = comm = cargo = jam = stealth = acc_bonus = 0.0
        weapons: list[dict] = []
        for p in self.parts:
            d = p.d
            mass += d.weight  # une pièce détruite conserve sa masse
            if p.is_destroyed:
                continue
            eff = p.efficiency
            st = d.stats
            gen += d.power_output * eff
            draw += d.power_draw * eff
            if d.category == "movement":
                move_speed = max(move_speed, st.get("speed", 0.0) * eff)
            elif d.category == "weapon":
                weapons.append({
                    "part_uid": p.uid, "def_id": d.id,
                    "range": st.get("range", 0.0) * (0.5 + 0.5 * eff),
                    "accuracy": min(0.95, st.get("accuracy", 0.0) * eff),
                    "damage": st.get("damage", 0.0) * eff,
                    "rate": st.get("rate", 0.0) * eff,
                    "guided": bool(st.get("guided", False)),
                })
            elif d.category == "sensor":
                detect = max(detect, st.get("range", 0.0) * eff)
                resolution = max(resolution, st.get("resolution", 0.0) * eff)
            comm = max(comm, st.get("comm_range", 0.0) * eff)
            cargo += st.get("cargo", 0.0) * eff
            jam = max(jam, st.get("jamming", 0.0) * eff)
            stealth = max(stealth, st.get("signature", 0.0) * eff)
            acc_bonus = max(acc_bonus, st.get("accuracy_bonus", 0.0) * eff)
        for w in weapons:
            w["accuracy"] = min(0.95, w["accuracy"] + acc_bonus)
        underpowered = draw > gen + 1e-9
        speed = move_speed / (1.0 + mass / 500.0)
        if underpowered:
            speed *= 0.5
        return {
            "mass": mass, "power_gen": gen, "power_draw": draw, "underpowered": underpowered,
            "speed": speed, "weapons": weapons, "detect_range": detect, "resolution": resolution,
            "comm_range": comm, "cargo": cargo, "jamming": jam,
            "signature": 1.0 - 0.6 * stealth, "accuracy_bonus": acc_bonus,
            "total_hp": self.total_hp(), "max_hp": self.max_hp(),
        }

    def estimated_value(self) -> float:
        return sum(p.d.price * p.d.quality * (0.3 + 0.7 * p.hp_fraction) for p in self.parts)

    def record_battle(self, *, win: bool | None, kills: int = 0, dmg_dealt: float = 0.0,
                      dmg_taken: float = 0.0) -> None:
        h = self.history
        h["battles"] += 1
        if win is True:
            h["wins"] += 1
        elif win is False:
            h["losses"] += 1
        h["kills"] += kills
        h["damage_dealt"] += dmg_dealt
        h["damage_taken"] += dmg_taken

    def to_dict(self) -> dict:
        return {
            "id": self.id, "name": self.name, "owner": self.owner,
            "grid_w": self.grid_w, "grid_h": self.grid_h,
            "parts": [{"**pos**": [getattr(p, "_x", 0), getattr(p, "_y", 0)], **p.to_dict()} for p in self.parts],
            "pos": list(self.pos), "district": self.district,
            "destroyed": self.destroyed, "escrowed": self.escrowed,
            "history": dict(self.history),
        }

    @classmethod
    def from_dict(cls, d: dict) -> "Mecha":
        m = cls(
            id=d["id"], name=d["name"], owner=d["owner"],
            grid_w=d["grid_w"], grid_h=d["grid_h"],
            pos=tuple(d.get("pos", (0.0, 0.0))), district=d.get("district"),
            destroyed=d.get("destroyed", False), escrowed=d.get("escrowed", False),
            history=d.get("history") or Mecha.history_factory(),
        )
        for pd in d["parts"]:
            pos = pd.pop("**pos**", [0, 0])
            p = PartInstance.from_dict(pd)
            p._x, p._y = pos  # type: ignore[attr-defined]
            m.parts.append(p)
        return m

    @staticmethod
    def history_factory() -> dict:
        return {"created_at": 0.0, "build_cost": 0.0, "battles": 0, "wins": 0, "losses": 0,
                "kills": 0, "damage_dealt": 0.0, "damage_taken": 0.0, "repairs": 0.0,
                "components_log": []}


@dataclass
class Blueprint:
    """Plan de méca : disposition uniquement, aucune pièce physique."""

    id: str
    name: str
    grid_w: int
    grid_h: int
    layout: list[dict]  # [{"def_id": str, "x": int, "y": int}]
    tested: bool = False
    validated: bool = False

    def validate(self) -> None:
        occ: set[tuple[int, int]] = set()
        for entry in self.layout:
            d = cat.get(entry["def_id"])
            x, y = entry["x"], entry["y"]
            if x < 0 or y < 0 or x + d.w > self.grid_w or y + d.h > self.grid_h:
                raise BuildError(f"hors grille : {d.id} en ({x},{y})")
            for dx in range(d.w):
                for dy in range(d.h):
                    cell = (x + dx, y + dy)
                    if cell in occ:
                        raise BuildError(f"chevauchement en {cell}")
                    occ.add(cell)

    def required_parts(self) -> dict[str, int]:
        req: dict[str, int] = {}
        for e in self.layout:
            req[e["def_id"]] = req.get(e["def_id"], 0) + 1
        return req

    def build(self, pool: list[PartInstance], *, mecha_id: str, name: str, owner: str,
              time: float = 0.0, build_cost: float = 0.0) -> Mecha:
        """Construit un méca en consommant de vraies pièces du pool.

        Les pièces gardent leur état réel : une pièce endommagée montée depuis
        l'inventaire reste endommagée sur le méca.
        """
        req = self.required_parts()
        by_def: dict[str, list[PartInstance]] = {}
        for p in pool:
            by_def.setdefault(p.def_id, []).append(p)
        chosen: list[PartInstance] = []
        for def_id, count in req.items():
            candidates = sorted(by_def.get(def_id, []), key=lambda p: -p.hp)
            if len(candidates) < count:
                raise InsufficientParts(
                    f"pièces insuffisantes : {def_id} ({len(candidates)}/{count})")
            chosen.extend(candidates[:count])
        m = Mecha(id=mecha_id, name=name, owner=owner, grid_w=self.grid_w, grid_h=self.grid_h)
        m.history["created_at"] = time
        m.history["build_cost"] = build_cost
        used = set()
        for entry in self.layout:
            part = next(p for p in chosen if p.uid not in used)
            used.add(part.uid)
            self_place(m, part, entry["x"], entry["y"])
        for p in chosen:
            if p.uid not in used:
                continue
            pool.remove(p)
        return m

    def to_dict(self) -> dict:
        return {"id": self.id, "name": self.name, "grid_w": self.grid_w, "grid_h": self.grid_h,
                "layout": [dict(e) for e in self.layout],
                "tested": self.tested, "validated": self.validated}

    @classmethod
    def from_dict(cls, d: dict) -> "Blueprint":
        return cls(id=d["id"], name=d["name"], grid_w=d["grid_w"], grid_h=d["grid_h"],
                   layout=[dict(e) for e in d["layout"]], tested=d.get("tested", False),
                   validated=d.get("validated", False))


def self_place(m: Mecha, part: PartInstance, x: int, y: int) -> None:
    m.place(part, x, y)


def add_to_inventory(inventory: list[PartInstance], part: PartInstance) -> None:
    part.mounted_on = None
    inventory.append(part)


def count_parts(inventory: list[PartInstance], def_id: str) -> int:
    return sum(1 for p in inventory if p.def_id == def_id and not p.is_destroyed)
