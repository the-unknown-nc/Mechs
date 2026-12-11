"""Quartiers de la ville : polygones irréguliers générés par découpe BSP.

La découpe est déterministe (dérivée de la seed du monde) et indépendante du
terrain : les quartiers pourront être régénérés seuls sans toucher aux routes,
aux bâtiments ou aux modifications du joueur (exigence de génération séparée).

Les zones commerciales sont de simples quartiers décoratifs : aucun commerce
fonctionnel, aucun vendeur, aucun marché n'existe dans ce jeu.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

from .seed import rng_for

DISTRICT_TYPES = (
    "residential",
    "industrial",
    "commercial_decor",
    "military_abandoned",
    "wasteland",
    "recovery_zone",
)

_NAME_PREFIXES = (
    "Fer", "Gris", "Rouille", "Acier", "Cendre", "Vieux", "Haut", "Bas",
    "Nord", "Sud", "Est", "Ouest", "Sable", "Ferrum", "Piton", "Orme",
)
_NAME_SUFFIXES = (
    "ville", "bourg", "forge", "hague", "clair", "mont", "champ", "val",
    "quai", "depot", "hangar", "puits", "croisee", "butte",
)


@dataclass
class DistrictSpec:
    name: str
    district_type: str
    polygon: list[list[float]] = field(default_factory=list)

    @property
    def center(self) -> tuple[float, float]:
        xs = [p[0] for p in self.polygon]
        ys = [p[1] for p in self.polygon]
        return (sum(xs) / len(xs), sum(ys) / len(ys))

    @property
    def area(self) -> float:
        return polygon_area(self.polygon)


def polygon_area(polygon: list[list[float]]) -> float:
    pts = polygon + [polygon[0]]
    return abs(
        sum(pts[i][0] * pts[i + 1][1] - pts[i + 1][0] * pts[i][1] for i in range(len(pts) - 1))
    ) / 2.0


def _split_polygon(
    polygon: list[list[float]], a: tuple[float, float], b: tuple[float, float]
) -> tuple[list[list[float]], list[list[float]]]:
    """Découpe un polygone convexe par la droite (a, b) en deux parties."""
    ax, ay = a
    bx, by = b
    dx, dy = bx - ax, by - ay

    def side(p: list[float]) -> float:
        return dx * (p[1] - ay) - dy * (p[0] - ax)

    left: list[list[float]] = []
    right: list[list[float]] = []

    def intersection(p1: list[float], p2: list[float]) -> list[float]:
        s1, s2 = side(p1), side(p2)
        t = s1 / (s1 - s2)
        return [p1[0] + (p2[0] - p1[0]) * t, p1[1] + (p2[1] - p1[1]) * t]

    n = len(polygon)
    for i in range(n):
        p1 = polygon[i]
        p2 = polygon[(i + 1) % n]
        s1, s2 = side(p1), side(p2)
        if s1 >= 0:
            left.append(p1)
        if s1 <= 0:
            right.append(p1)
        if (s1 > 0 and s2 < 0) or (s1 < 0 and s2 > 0):
            pt = intersection(p1, p2)
            left.append(pt)
            right.append(pt)
    return left, right


class DistrictGenerator:
    """Génère les quartiers d'une zone urbaine par subdivisions successives."""

    def __init__(
        self,
        world_seed: str,
        city_center: tuple[float, float] = (0.0, 0.0),
        city_radius: float = 2400.0,
        target_districts: int = 24,
        min_area: float = 60_000.0,
    ) -> None:
        self.world_seed = world_seed
        self.city_center = city_center
        self.city_radius = city_radius
        self.target_districts = target_districts
        self.min_area = min_area

    def _make_name(self, index: int) -> str:
        rng = rng_for(self.world_seed, "district-name", index)
        return f"{rng.choice(_NAME_PREFIXES)} {rng.choice(_NAME_SUFFIXES)} {index + 1}"

    def _assign_type(self, index: int) -> str:
        rng = rng_for(self.world_seed, "district-type", index)
        return rng.choices(
            DISTRICT_TYPES,
            weights=[0.30, 0.25, 0.15, 0.10, 0.15, 0.05],
            k=1,
        )[0]

    def generate(self) -> list[DistrictSpec]:
        cx, cy = self.city_center
        r = self.city_radius
        seed_poly: list[list[float]] = [
            [cx - r, cy - r],
            [cx + r, cy - r],
            [cx + r, cy + r],
            [cx - r, cy + r],
        ]
        polys: list[list[list[float]]] = [seed_poly]
        rng = rng_for(self.world_seed, "district-layout")

        while len(polys) < self.target_districts:
            polys.sort(key=polygon_area, reverse=True)
            target = polys.pop(0)
            if polygon_area(target) <= self.min_area:
                polys.append(target)
                break
            xs = [p[0] for p in target]
            ys = [p[1] for p in target]
            w, h = max(xs) - min(xs), max(ys) - min(ys)
            fraction = rng.uniform(0.35, 0.65)
            jitter = 0.18
            if w >= h:
                xcut = min(xs) + w * fraction
                j = h * jitter
                cut_a = (xcut, min(ys) + rng.uniform(0, j))
                cut_b = (xcut + rng.uniform(-j, j), max(ys))
                left, right = _split_polygon(target, cut_a, cut_b)
            else:
                ycut = min(ys) + h * fraction
                j = w * jitter
                cut_a = (min(xs) + rng.uniform(0, j), ycut)
                cut_b = (max(xs), ycut + rng.uniform(-j, j))
                left, right = _split_polygon(target, cut_a, cut_b)
            if polygon_area(left) < 1.0 or polygon_area(right) < 1.0:
                polys.append(target)
                break
            polys.extend([left, right])

        districts: list[DistrictSpec] = []
        for index, poly in enumerate(polys):
            poly = [[round(p[0], 2), round(p[1], 2)] for p in poly]
            districts.append(
                DistrictSpec(
                    name=self._make_name(index),
                    district_type=self._assign_type(index),
                    polygon=poly,
                )
            )
        return districts


def generate_districts(
    world_seed: str,
    city_center: tuple[float, float] = (0.0, 0.0),
    city_radius: float = 2400.0,
    target_districts: int = 24,
) -> list[DistrictSpec]:
    return DistrictGenerator(world_seed, city_center, city_radius, target_districts).generate()
