"""Génération du terrain par chunk (bruit de valeur fractal, seed reproductible).

Le terrain est généré à la demande, chunk par chunk : seul le contenu réellement
visité occupe de la mémoire (contrainte serveur 4 Go). Les chunks modifiés par
le joueur sont persistés en base et rechargés tels quels.
"""

from __future__ import annotations

import enum
import math

from .seed import stable_seed

CHUNK_SIZE = 64

#: Alphabet de persistance : 1 caractère par tile (compact en base et en JSON).
TERRAIN_CHARS = "~,.o^"


class Terrain(enum.IntEnum):
    WATER = 0
    SAND = 1
    PLAIN = 2
    ROCK = 3
    MOUNTAIN = 4

    @property
    def char(self) -> str:
        return TERRAIN_CHARS[self.value]


def encode_terrain(grid: list[list[int]]) -> str:
    return "".join(TERRAIN_CHARS[t] for row in grid for t in row)


def decode_terrain(data: str, size: int) -> list[list[int]]:
    if len(data) != size * size:
        raise ValueError(f"Terrain de taille invalide: {len(data)} != {size * size}")
    index = {c: i for i, c in enumerate(TERRAIN_CHARS)}
    flat = [index[c] for c in data]
    return [flat[r * size : (r + 1) * size] for r in range(size)]


class TerrainGenerator:
    """Bruit fractal déterministe : même monde + mêmes coordonnées => même tile."""

    WATER_LEVEL = 0.36
    SAND_LEVEL = 0.42
    ROCK_LEVEL = 0.62
    MOUNTAIN_LEVEL = 0.72

    def __init__(self, world_seed: str, size_chunks: int) -> None:
        self.world_seed = world_seed
        self.size_chunks = size_chunks

    def _lattice(self, x: int, y: int, key: str) -> float:
        h = stable_seed(self.world_seed, key, x, y)
        return (h % 1_000_000) / 1_000_000

    def _value_noise(self, x: float, y: float, key: str) -> float:
        x0, y0 = math.floor(x), math.floor(y)
        fx, fy = x - x0, y - y0
        sx = fx * fx * (3 - 2 * fx)
        sy = fy * fy * (3 - 2 * fy)
        v00 = self._lattice(x0, y0, key)
        v10 = self._lattice(x0 + 1, y0, key)
        v01 = self._lattice(x0, y0 + 1, key)
        v11 = self._lattice(x0 + 1, y0 + 1, key)
        top = v00 + (v10 - v00) * sx
        bottom = v01 + (v11 - v01) * sx
        return top + (bottom - top) * sy

    def _fbm(self, x: float, y: float, key: str, octaves: int = 4) -> float:
        amplitude = 1.0
        frequency = 1.0
        total = 0.0
        norm = 0.0
        for octave in range(octaves):
            total += self._value_noise(x * frequency, y * frequency, f"{key}:{octave}") * amplitude
            norm += amplitude
            amplitude *= 0.5
            frequency *= 2.0
        return total / norm

    def elevation(self, wx: float, wy: float) -> float:
        return self._fbm(wx / 180.0, wy / 180.0, "elevation")

    def tile_terrain(self, wx: int, wy: int) -> Terrain:
        e = self.elevation(wx, wy)
        if e < self.WATER_LEVEL:
            return Terrain.WATER
        if e < self.SAND_LEVEL:
            return Terrain.SAND
        if e < self.ROCK_LEVEL:
            return Terrain.PLAIN
        if e < self.MOUNTAIN_LEVEL:
            return Terrain.ROCK
        return Terrain.MOUNTAIN

    def generate_chunk(self, cx: int, cy: int, chunk_size: int = CHUNK_SIZE) -> list[list[int]]:
        base_x = cx * chunk_size
        base_y = cy * chunk_size
        return [
            [self.tile_terrain(base_x + x, base_y + y).value for x in range(chunk_size)]
            for y in range(chunk_size)
        ]
