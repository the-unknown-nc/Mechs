"""Service monde : création, quartiers, chunks, modifications, statistiques."""

from __future__ import annotations

import json
import logging

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import async_sessionmaker

from ..config import Settings
from ..db.models import Chunk, District, World, WorldModification
from ..errors import ConflictError, NotFoundError
from .chunks import ChunkManager
from .districts import DistrictSpec, generate_districts

logger = logging.getLogger(__name__)


class WorldService:
    def __init__(self, session_factory: async_sessionmaker, settings: Settings) -> None:
        self.session_factory = session_factory
        self.settings = settings
        self._managers: dict[str, ChunkManager] = {}

    # -------------------------------------------------------------- mondes

    async def create_world(self, name: str, seed: str | None = None, params: dict | None = None) -> World:
        async with self.session_factory() as session:
            existing = await session.scalar(select(World).where(World.name == name))
            if existing is not None:
                raise ConflictError(f"Un monde nommé '{name}' existe déjà")
            world = World(name=name, seed=seed or self.settings.world_seed, params=json.dumps(params or {}))
            session.add(world)
            await session.commit()
            await session.refresh(world)
        await self._persist_districts(world)
        logger.info("Monde créé: %s (seed=%s)", name, world.seed)
        return world

    async def _persist_districts(self, world: World) -> None:
        specs: list[DistrictSpec] = generate_districts(world.seed)
        async with self.session_factory() as session:
            await session.execute(delete(District).where(District.world_id == world.id))
            for spec in specs:
                cx, cy = spec.center
                session.add(
                    District(
                        world_id=world.id,
                        name=spec.name,
                        district_type=spec.district_type,
                        polygon=json.dumps(spec.polygon),
                        center_x=cx,
                        center_y=cy,
                        area=spec.area,
                    )
                )
            await session.commit()

    async def get_world(self, world_id: str) -> World:
        async with self.session_factory() as session:
            world = await session.get(World, world_id)
        if world is None:
            raise NotFoundError(f"Monde inconnu: {world_id}")
        return world

    async def list_worlds(self) -> list[World]:
        async with self.session_factory() as session:
            result = await session.execute(select(World).order_by(World.created_at))
            return list(result.scalars())

    async def delete_world(self, world_id: str) -> None:
        world = await self.get_world(world_id)
        async with self.session_factory() as session:
            await session.execute(delete(Chunk).where(Chunk.world_id == world.id))
            await session.execute(delete(District).where(District.world_id == world.id))
            await session.execute(delete(WorldModification).where(WorldModification.world_id == world.id))
            await session.delete(world)
            await session.commit()
        self._managers.pop(world_id, None)
        logger.info("Monde supprimé: %s", world_id)

    # --------------------------------------------------------------- chunks

    def chunk_manager(self, world: World) -> ChunkManager:
        manager = self._managers.get(world.id)
        if manager is None:
            manager = ChunkManager(world.id, world.seed, self.session_factory, self.settings)
            self._managers[world.id] = manager
        return manager

    async def get_chunk(self, world_id: str, cx: int, cy: int) -> ChunkManager:
        world = await self.get_world(world_id)
        manager = self.chunk_manager(world)
        await manager.get_chunk(cx, cy)
        return manager

    async def set_tiles(self, world_id: str, cx: int, cy: int, tiles: list[list[int]]) -> dict:
        world = await self.get_world(world_id)
        manager = self.chunk_manager(world)
        chunk = await manager.set_tiles(cx, cy, tiles)
        await self.record_modification(
            world.id, "terrain_tiles", {"cx": cx, "cy": cy, "count": len(tiles)}
        )
        return {"cx": cx, "cy": cy, "version": chunk.version, "tiles_applied": len(tiles)}

    async def flush_world(self, world_id: str) -> int:
        world = await self.get_world(world_id)
        return await self.chunk_manager(world).flush()

    async def flush_all(self) -> int:
        total = 0
        for manager in list(self._managers.values()):
            total += await manager.flush()
        return total

    # ------------------------------------------------------- modifications

    async def record_modification(self, world_id: str, kind: str, payload: dict) -> None:
        async with self.session_factory() as session:
            session.add(
                WorldModification(
                    world_id=world_id, kind=kind, payload=json.dumps(payload, default=str)
                )
            )
            await session.commit()

    async def list_modifications(self, world_id: str, limit: int = 100) -> list[WorldModification]:
        async with self.session_factory() as session:
            result = await session.execute(
                select(WorldModification)
                .where(WorldModification.world_id == world_id)
                .order_by(WorldModification.id.desc())
                .limit(limit)
            )
            return list(result.scalars())

    # ------------------------------------------------------------ quartiers

    async def list_districts(self, world_id: str) -> list[District]:
        await self.get_world(world_id)
        async with self.session_factory() as session:
            result = await session.execute(
                select(District).where(District.world_id == world_id).order_by(District.name)
            )
            return list(result.scalars())

    # ------------------------------------------------------------ statistiques

    async def stats(self, world_id: str) -> dict:
        world = await self.get_world(world_id)
        manager = self.chunk_manager(world)
        async with self.session_factory() as session:
            persisted = await session.scalar(
                select(Chunk.world_id).where(Chunk.world_id == world_id).limit(1)
            )
        return {
            "world_id": world.id,
            "name": world.name,
            "seed": world.seed,
            "persisted_chunks_exist": persisted is not None,
            "chunks": manager.stats(),
        }
