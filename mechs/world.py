"""Monde ouvert : génération seedée de la carte, quartiers polygonaux,
routes, ressources, points de récupération, et état global persistant.
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field

from . import config as cfg
from .economy import Market
from .mecha import Mecha, Blueprint, PartInstance

TERRAINS = ("desert", "plains", "mountains", "rocky", "ruins", "industrial", "military", "commercial")

TERRAIN_RESOURCES = {
    "desert": {"scrap": 30, "components": 2},
    "plains": {"scrap": 15, "components": 1},
    "mountains": {"scrap": 10, "components": 0},
    "rocky": {"scrap": 12, "components": 1},
    "ruins": {"scrap": 40, "components": 4},
    "industrial": {"scrap": 55, "components": 6},
    "military": {"scrap": 35, "components": 8},
    "commercial": {"scrap": 20, "components": 3},
}

POI_TYPES = ("scrapyard", "warehouse", "factory", "mech_graveyard", "logistics_center", "abandoned_base")

_NAME_A = ("Fer", "Rouille", "Cendre", "Orage", "Sable", "Acier", "Fumée", "Crate", "Vortex", "Ember")
_NAME_B = ("ville", "fort", "dépot", "bassin", "champ", "carrière", "avant-poste", "junction", "gare", "chantier")


# ---------------------------------------------------------------- Voronoï
def _clip_halfplane(poly: list[tuple[float, float]], a: float, b: float, c: float):
    """Garde la partie du polygone vérifiant a*x + b*y <= c (Sutherland-Hodgman)."""
    res: list[tuple[float, float]] = []
    n = len(poly)
    if n == 0:
        return res
    for i in range(n):
        p, q = poly[i], poly[(i + 1) % n]
        fp = a * p[0] + b * p[1] - c
        fq = a * q[0] + b * q[1] - c
        if fp <= 0:
            res.append(p)
        if (fp < 0 < fq) or (fq < 0 < fp):
            t = fp / (fp - fq)
            res.append((p[0] + t * (q[0] - p[0]), p[1] + t * (q[1] - p[1])))
    return res


def _voronoi_cells(sites, width: float, height: float) -> list[list[tuple[float, float]]]:
    cells = []
    for i, (xi, yi) in enumerate(sites):
        poly = [(0.0, 0.0), (width, 0.0), (width, height), (0.0, height)]
        for j, (xj, yj) in enumerate(sites):
            if i == j:
                continue
            dx, dy = xj - xi, yj - yi
            mx, my = (xi + xj) / 2.0, (yi + yj) / 2.0
            poly = _clip_halfplane(poly, dx, dy, dx * mx + dy * my)
        cells.append(poly)
    return cells


def _polygon_centroid(poly) -> tuple[float, float]:
    if not poly:
        return (0.0, 0.0)
    xs = [p[0] for p in poly]
    ys = [p[1] for p in poly]
    return (sum(xs) / len(xs), sum(ys) / len(ys))


def _point_in_poly(pt, poly) -> bool:
    x, y = pt
    inside = False
    n = len(poly)
    for i in range(n):
        x1, y1 = poly[i]
        x2, y2 = poly[(i + 1) % n]
        if (y1 > y) != (y2 > y):
            xin = x1 + (y - y1) * (x2 - x1) / (y2 - y1)
            if x < xin:
                inside = not inside
    return inside


# ---------------------------------------------------------------- Quartiers
@dataclass
class District:
    id: str
    name: str
    terrain: str
    polygon: list[tuple[float, float]]
    owner: str | None = None
    danger: float = 0.0
    resources: dict = field(default_factory=dict)
    pois: list[dict] = field(default_factory=list)
    base: dict | None = None
    neighbors: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {"id": self.id, "name": self.name, "terrain": self.terrain,
                "polygon": [list(p) for p in self.polygon], "owner": self.owner,
                "danger": self.danger, "resources": dict(self.resources),
                "pois": [dict(p) for p in self.pois],
                "base": dict(self.base) if self.base else None,
                "neighbors": list(self.neighbors)}

    @classmethod
    def from_dict(cls, d: dict) -> "District":
        return cls(id=d["id"], name=d["name"], terrain=d["terrain"],
                   polygon=[tuple(p) for p in d["polygon"]], owner=d.get("owner"),
                   danger=d.get("danger", 0.0), resources=dict(d.get("resources", {})),
                   pois=[dict(p) for p in d.get("pois", [])],
                   base=dict(d["base"]) if d.get("base") else None,
                   neighbors=list(d.get("neighbors", [])))


def generate_districts(seed: int, width: float = 2000.0, height: float = 2000.0,
                       n_districts: int = 24) -> tuple[dict[str, District], list[tuple[str, str]]]:
    """Génération déterministe : même seed => mêmes quartiers, noms, polygones, routes."""
    rng = random.Random(f"map:{seed}")
    # points espacés (rejet deterministe) pour éviter les cellules dégénérées
    sites: list[tuple[float, float]] = []
    attempts = 0
    min_dist = min(width, height) / (n_districts ** 0.5) * 0.55
    while len(sites) < n_districts and attempts < 20000:
        attempts += 1
        p = (rng.uniform(0, width), rng.uniform(0, height))
        if all((p[0] - q[0]) ** 2 + (p[1] - q[1]) ** 2 >= min_dist ** 2 for q in sites):
            sites.append(p)
    if len(sites) < n_districts:
        while len(sites) < n_districts:
            sites.append((rng.uniform(0, width), rng.uniform(0, height)))

    cells = _voronoi_cells(sites, width, height)
    districts: dict[str, District] = {}
    ids = [f"d{i:03d}" for i in range(len(sites))]
    for i, (site, cell) in enumerate(zip(sites, cells)):
        terrain = rng.choices(TERRAINS, weights=[3, 3, 2, 2, 3, 2, 2, 2], k=1)[0]
        name = f"{rng.choice(_NAME_A)} {rng.choice(_NAME_B)}"
        res = dict(TERRAIN_RESOURCES[terrain])
        res["scrap"] = int(res["scrap"] * rng.uniform(0.7, 1.4))
        res["components"] = int(res["components"] * rng.uniform(0.5, 1.8))
        d = District(
            id=ids[i], name=name, terrain=terrain,
            polygon=sorted(set((round(x, 2), round(y, 2)) for x, y in cell)),
            danger=round(rng.uniform(0.0, 1.0), 2), resources=res,
        )
        for _ in range(rng.randint(0, 3)):
            d.pois.append({
                "type": rng.choice(POI_TYPES),
                "pos": [round(rng.uniform(0, width), 1), round(rng.uniform(0, height), 1)],
                "stock": {"scrap": rng.randint(5, 40), "components": rng.randint(0, 6)},
                "depleted": False,
            })
        districts[d.id] = d

    # adjacence : deux quartiers sont voisins si un site tombe dans le polygone
    # de l'autre à distance de seuil ; approche robuste : voisins = k plus proches
    pairs: list[tuple[float, str, str]] = []
    for i in range(len(sites)):
        for j in range(i + 1, len(sites)):
            dist = ((sites[i][0] - sites[j][0]) ** 2 + (sites[i][1] - sites[j][1]) ** 2) ** 0.5
            pairs.append((dist, ids[i], ids[j]))
    pairs.sort()
    k_nearest = 3
    nearest_count: dict[str, int] = {i: 0 for i in ids}
    edges: set[tuple[str, str]] = set()
    for dist, a, b in pairs:
        if nearest_count[a] < k_nearest and nearest_count[b] < k_nearest:
            edges.add((min(a, b), max(a, b)))
            nearest_count[a] += 1
            nearest_count[b] += 1
    # connexité garantie : union-find, on ajoute l'arête la plus courte qui relie
    parent = {i: i for i in ids}

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for dist, a, b in pairs:
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[ra] = rb
            edges.add((min(a, b), max(a, b)))
    for a, b in edges:
        districts[a].neighbors.append(b)
        districts[b].neighbors.append(a)
    roads = sorted(edges)
    return districts, roads


# ---------------------------------------------------------------- Monde
@dataclass
class World:
    id: str
    seed: int
    width: float
    height: float
    time: float = 0.0
    tick_count: int = 0
    paused: bool = False
    allow_untested_blueprints: bool = False
    districts: dict[str, District] = field(default_factory=dict)
    roads: list[tuple[str, str]] = field(default_factory=list)
    gangs: dict = field(default_factory=dict)          # gang_id -> Gang
    mechas: dict[str, Mecha] = field(default_factory=dict)
    blueprints: dict[str, Blueprint] = field(default_factory=dict)
    inventories: dict[str, list[PartInstance]] = field(default_factory=dict)
    budgets: dict[str, float] = field(default_factory=dict)
    wrecks: dict = field(default_factory=dict)
    auctions: dict = field(default_factory=dict)
    market: Market = field(default_factory=Market)
    battle_log: list = field(default_factory=list)
    events: list = field(default_factory=list)
    event_seq: int = 0
    focus: dict | None = None            # position du joueur {x, y, district}
    runtime: dict = field(default_factory=dict)  # état de combat détaillé par méca
    player_reputation: dict = field(default_factory=dict)  # gang_id -> score
    missions: dict = field(default_factory=dict)  # mission_id -> Mission
    initial_config: dict | None = None   # snapshot de configuration validée (reset)

    def inventory(self, owner: str) -> list[PartInstance]:
        return self.inventories.setdefault(owner, [])

    def budget_of(self, owner: str) -> float:
        return self.budgets.get(owner, 0.0)

    def pay(self, owner: str, amount: float) -> bool:
        if self.budget_of(owner) < amount:
            return False
        self.budgets[owner] = self.budget_of(owner) - amount
        return True

    def earn(self, owner: str, amount: float) -> None:
        self.budgets[owner] = self.budget_of(owner) + amount

    def districts_of(self, owner: str) -> list[District]:
        return [d for d in self.districts.values() if d.owner == owner]

    def mechas_in(self, district_id: str) -> list[Mecha]:
        return [m for m in self.mechas.values() if m.district == district_id and not m.destroyed]

    def append_event(self, etype: str, **data) -> None:
        self.event_seq += 1
        self.events.append({"seq": self.event_seq, "time": round(self.time, 2), "type": etype, **data})
        if len(self.events) > cfg.MAX_EVENTS:
            del self.events[: len(self.events) - cfg.MAX_EVENTS]

    def to_dict(self) -> dict:
        return {
            "id": self.id, "seed": self.seed, "width": self.width, "height": self.height,
            "time": self.time, "tick_count": self.tick_count, "paused": self.paused,
            "allow_untested_blueprints": self.allow_untested_blueprints,
            "districts": {k: v.to_dict() for k, v in self.districts.items()},
            "roads": [list(r) for r in self.roads],
            "gangs": {k: v.to_dict() for k, v in self.gangs.items()},
            "mechas": {k: v.to_dict() for k, v in self.mechas.items()},
            "blueprints": {k: v.to_dict() for k, v in self.blueprints.items()},
            "inventories": {k: [p.to_dict() for p in v] for k, v in self.inventories.items()},
            "budgets": dict(self.budgets),
            "wrecks": {k: dict(v) for k, v in self.wrecks.items()},
            "auctions": {k: v.to_dict() for k, v in self.auctions.items()},
            "market": self.market.to_dict(),
            "battle_log": [dict(b) for b in self.battle_log],
            "events": [dict(e) for e in self.events],
            "event_seq": self.event_seq,
            "focus": dict(self.focus) if self.focus else None,
            "runtime": _runtime_to_dict(self.runtime),
            "player_reputation": dict(self.player_reputation),
            "missions": {k: v.to_dict() for k, v in self.missions.items()},
            "initial_config": self.initial_config,
        }

    @classmethod
    def from_dict(cls, d: dict) -> "World":
        from .factions import Gang
        from .economy import Auction
        w = cls(
            id=d["id"], seed=d["seed"], width=d["width"], height=d["height"],
            time=d.get("time", 0.0), tick_count=d.get("tick_count", 0),
            paused=d.get("paused", False),
            allow_untested_blueprints=d.get("allow_untested_blueprints", False),
        )
        w.districts = {k: District.from_dict(v) for k, v in d["districts"].items()}
        w.roads = [tuple(r) for r in d.get("roads", [])]
        w.gangs = {k: Gang.from_dict(v) for k, v in d.get("gangs", {}).items()}
        w.mechas = {k: Mecha.from_dict(v) for k, v in d["mechas"].items()}
        w.blueprints = {k: Blueprint.from_dict(v) for k, v in d["blueprints"].items()}
        w.inventories = {k: [PartInstance.from_dict(p) for p in v]
                         for k, v in d.get("inventories", {}).items()}
        w.budgets = dict(d.get("budgets", {}))
        w.wrecks = {k: dict(v) for k, v in d.get("wrecks", {}).items()}
        w.auctions = {k: Auction.from_dict(v) for k, v in d.get("auctions", {}).items()}
        w.market = Market.from_dict(d.get("market", {}))
        w.battle_log = [dict(b) for b in d.get("battle_log", [])]
        w.events = [dict(e) for e in d.get("events", [])]
        w.event_seq = d.get("event_seq", 0)
        w.focus = dict(d["focus"]) if d.get("focus") else None
        w.runtime = _runtime_from_dict(d.get("runtime", {}))
        w.player_reputation = dict(d.get("player_reputation", {}))
        from .missions import Mission
        w.missions = {k: Mission.from_dict(v) for k, v in d.get("missions", {}).items()}
        w.initial_config = d.get("initial_config")
        return w


def _runtime_to_dict(runtime: dict) -> dict:
    out = {}
    for k, v in runtime.items():
        if k == "_projectiles":
            out[k] = [dict(p) for p in v]
        else:
            out[k] = {"cooldowns": dict(v.get("cooldowns", {})),
                      "detected": sorted(v.get("detected", [])),
                      "waypoint": v.get("waypoint")}
    return out


def _runtime_from_dict(d: dict) -> dict:
    out = {}
    for k, v in d.items():
        if k == "_projectiles":
            out[k] = [dict(p) for p in v]
        else:
            out[k] = {"cooldowns": dict(v.get("cooldowns", {})),
                      "detected": set(v.get("detected", [])),
                      "waypoint": v.get("waypoint")}
    return out


def create_world(seed: int, *, world_id: str = "world-1", width: float = 2000.0,
                 height: float = 2000.0, n_districts: int = 24) -> World:
    districts, roads = generate_districts(seed, width, height, n_districts)
    w = World(id=world_id, seed=seed, width=width, height=height,
              districts=districts, roads=roads)
    w.inventories[cfg.PLAYER_ID] = []
    w.budgets[cfg.PLAYER_ID] = cfg.PLAYER_START_BUDGET
    w.initial_config = w.to_dict()
    return w
