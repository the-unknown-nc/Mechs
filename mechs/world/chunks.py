"""Système de chunks : chargement à la demande, cache LRU borné, persistance.

Le monde est immense mais seuls les chunks actifs sont simulés et conservés en
mémoire. Un chunk généré puis modifié est marqué « sale » et écrit en base lors
d'un flush (sauvegarde périodique ou explicite). Un chunk jamais modifié peut
toujours être régénéré depuis la seed : il n'occupe donc aucune place en base.
"""

from __future__ import annotations

import json
import logging
from collections import OrderedDict
from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker

from ..config import Settings
from ..db.models import Chunk
from ..errors import ValidationError
from .terrain import TERRAIN_CHARS, TerrainGenerator, decode_terrain, encode_terrain

logger = logging.getLogger(__name__)


@dataclass(frozen=True, order=True)
class ChunkCoord:
    cx: int
    cy: int


@dataclass
class ChunkData:
    coord: ChunkCoord
    terrain: list[list[int]] = field(default_factory=list)
    version: int = 0
    dirty: bool = False


class ChunkManager:
    """Gère les chunks d'un monde : cache, génération, édition, flush."""

    def __init__(
        self,
        world_id: str,
        world_seed: str,
        session_factory: async_sessionmaker,
        settings: Settings,
    ) -> None:
        self.world_id = world_id
        self.world_seed = world_seed
        self.session_factory = session_factory
        self.settings = settings
        self.generator = TerrainGenerator(world_seed, settings.world_size_chunks)
        self._cache: OrderedDict[ChunkCoord, ChunkData] = OrderedDict()

    # ------------------------------------------------------------------ cache

    def _touch(self, chunk: ChunkData) -> ChunkData:
        self._cache.move_to_end(chunk.coord)
        self._evict_if_needed()
        return chunk

    def _evict_if_needed(self) -> int:
        evicted = 0
        while len(self._cache) > self.settings.max_cached_chunks:
            evicted_any = False
            for coord, chunk in list(self._cache.items()):
                if not chunk.dirty:
                    del self._cache[coord]
                    evicted += 1
                    evicted_any = True
                    break
            if not evicted_any:
                logger.warning(
                    "Cache plein de chunks sales (%d) ; flush requis pour évacuer",
                    len(self._cache),
                )
                break
        return evicted

    # ------------------------------------------------------------ chargement

    async def get_chunk(self, cx: int, cy: int) -> ChunkData:
        if not self.in_bounds(cx, cy):
            raise ValidationError(
                f"Chunk hors limites ({cx},{cy})",
                details={"bounds": self.settings.world_size_chunks},
            )
        coord = ChunkCoord(cx, cy)
        if coord in self._cache:
            return self._touch(self._cache[coord])

        size = self.settings.chunk_size
        async with self.session_factory() as session:
            row = await session.get(Chunk, {"world_id": self.world_id, "cx": cx, "cy": cy})
        if row is not None:
            chunk = ChunkData(coord=coord, terrain=decode_terrain(row.terrain, size), version=row.version)
        else:
            chunk = ChunkData(coord=coord, terrain=self.generator.generate_chunk(cx, cy, size))
        self._cache[coord] = chunk
        return self._touch(chunk)

    def in_bounds(self, cx: int, cy: int) -> bool:
        n = self.settings.world_size_chunks
        origin = -(n // 2)
        return origin <= cx < origin + n and origin <= cy < origin + n

    # ------------------------------------------------------------- édition

    async def set_tiles(self, cx: int, cy: int, tiles: list[list[int]]) -> ChunkData:
        """Applique des éditions locales ``[x, y, terrain]`` dans le chunk."""
        chunk = await self.get_chunk(cx, cy)
        size = self.settings.chunk_size
        for x, y, terrain in tiles:
            if not (0 <= x < size and 0 <= y < size):
                raise ValidationError(
                    f"Tile ({x},{y}) hors du chunk ({cx},{cy})",
                    details={"chunk_size": size},
                )
            if terrain not in range(len(TERRAIN_CHARS)):
                raise ValidationError(f"Type de terrain inconnu: {terrain}")
            chunk.terrain[y][x] = terrain
        chunk.dirty = True
        return chunk

    # ---------------------------------------------------------- persistance

    async def flush(self) -> int:
        """Écrit tous les chunks sales en base. Retourne le nombre écrit."""
        dirty = [c for c in self._cache.values() if c.dirty]
        if not dirty:
            return 0
        async with self.session_factory() as session:
            for chunk in dirty:
                row = await session.get(
                    Chunk, {"world_id": self.world_id, "cx": chunk.coord.cx, "cy": chunk.coord.cy}
                )
                encoded = encode_terrain(chunk.terrain)
                if row is None:
                    session.add(
                        Chunk(
                            world_id=self.world_id,
                            cx=chunk.coord.cx,
                            cy=chunk.coord.cy,
                            version=chunk.version + 1,
                            terrain=encoded,
                        )
                    )
                else:
                    row.terrain = encoded
                    row.version = chunk.version + 1
                chunk.version += 1
                chunk.dirty = False
            await session.commit()
        logger.info("Flush de %d chunks pour le monde %s", len(dirty), self.world_id)
        return len(dirty)

    # -------------------------------------------------------------- divers

    def stats(self) -> dict:
        dirty = sum(1 for c in self._cache.values() if c.dirty)
        tiles_per_chunk = self.settings.chunk_size * self.settings.chunk_size
        estimated_bytes = len(self._cache) * tiles_per_chunk * 8
        return {
            "cached_chunks": len(self._cache),
            "dirty_chunks": dirty,
            "max_cached_chunks": self.settings.max_cached_chunks,
            "estimated_cache_mib": round(estimated_bytes / (1024 * 1024), 2),
        }

    def clear_cache(self) -> None:
        self._cache.clear()

    def export_cache(self) -> list[dict]:
        return [
            {
                "cx": c.coord.cx,
                "cy": c.coord.cy,
                "version": c.version,
                "terrain": encode_terrain(c.terrain),
            }
            for c in self._cache.values()
        ]

    def import_chunk(self, cx: int, cy: int, version: int, terrain: str) -> None:
        size = self.settings.chunk_size
        chunk = ChunkData(
            coord=ChunkCoord(cx, cy),
            terrain=decode_terrain(terrain, size),
            version=version,
        )
        self._cache[chunk.coord] = chunk


def dumps_json(obj: object) -> str:
    return json.dumps(obj, separators=(",", ":"), ensure_ascii=False)
