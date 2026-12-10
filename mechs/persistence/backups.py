"""Sauvegardes complètes d'un monde : export/restauration JSON.

Une sauvegarde contient : les métadonnées du monde, les quartiers, tous les
chunks persistés (modifiés) et le journal des modifications. La restauration
remplace l'état actuel du monde par celui de la sauvegarde choisie.
"""

from __future__ import annotations

import json
import logging
import os
import uuid

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import async_sessionmaker

from ..config import Settings
from ..db.models import Chunk, District, Snapshot, World, WorldModification
from ..errors import NotFoundError, StorageError
from ..world import WorldService

logger = logging.getLogger(__name__)


class BackupManager:
    def __init__(self, session_factory: async_sessionmaker, settings: Settings, worlds: WorldService):
        self.session_factory = session_factory
        self.settings = settings
        self.worlds = worlds
        os.makedirs(settings.backup_dir, exist_ok=True)

    def _snapshot_path(self, world_id: str, snapshot_id: str) -> str:
        return os.path.join(self.settings.backup_dir, f"{world_id}_{snapshot_id}.json")

    async def create_snapshot(self, world_id: str, label: str) -> Snapshot:
        world = await self.worlds.get_world(world_id)
        await self.worlds.flush_world(world_id)
        manager = self.worlds.chunk_manager(world)

        async with self.session_factory() as session:
            chunks = (
                await session.execute(select(Chunk).where(Chunk.world_id == world_id))
            ).scalars().all()
            districts = (
                await session.execute(select(District).where(District.world_id == world_id))
            ).scalars().all()
            modifications = (
                await session.execute(
                    select(WorldModification).where(WorldModification.world_id == world_id)
                )
            ).scalars().all()

            payload = {
                "format": "mechs-snapshot",
                "format_version": 1,
                "world": {
                    "id": world.id,
                    "name": world.name,
                    "seed": world.seed,
                    "params": world.params,
                },
                "districts": [
                    {
                        "name": d.name,
                        "district_type": d.district_type,
                        "polygon": json.loads(d.polygon),
                        "center_x": d.center_x,
                        "center_y": d.center_y,
                        "area": d.area,
                    }
                    for d in districts
                ],
                "chunks": [
                    {"cx": c.cx, "cy": c.cy, "version": c.version, "terrain": c.terrain}
                    for c in chunks
                ],
                "modifications": [
                    {"kind": m.kind, "payload": m.payload, "created_at": m.created_at.isoformat()}
                    for m in modifications
                ],
            }

        snapshot = Snapshot(id=uuid.uuid4().hex, world_id=world_id, label=label, path="")
        path = self._snapshot_path(world_id, snapshot.id)
        try:
            with open(path, "w", encoding="utf-8") as fh:
                json.dump(payload, fh, ensure_ascii=False)
        except OSError as exc:
            raise StorageError(f"Écriture de la sauvegarde impossible: {exc}") from exc
        snapshot.path = path

        async with self.session_factory() as session:
            session.add(snapshot)
            await session.commit()
        manager.clear_cache()
        logger.info("Sauvegarde créée: %s (%d chunks)", path, len(payload["chunks"]))
        return snapshot

    async def list_snapshots(self, world_id: str) -> list[Snapshot]:
        await self.worlds.get_world(world_id)
        async with self.session_factory() as session:
            result = await session.execute(
                select(Snapshot)
                .where(Snapshot.world_id == world_id)
                .order_by(Snapshot.created_at.desc())
            )
            return list(result.scalars())

    async def restore_snapshot(self, world_id: str, snapshot_id: str) -> dict:
        await self.worlds.get_world(world_id)
        async with self.session_factory() as session:
            snapshot = await session.get(Snapshot, snapshot_id)
        if snapshot is None or snapshot.world_id != world_id:
            raise NotFoundError(f"Sauvegarde inconnue: {snapshot_id}")
        try:
            with open(snapshot.path, encoding="utf-8") as fh:
                payload = json.load(fh)
        except (OSError, json.JSONDecodeError) as exc:
            raise StorageError(f"Sauvegarde illisible: {exc}") from exc

        manager = self.worlds.chunk_manager(await self.worlds.get_world(world_id))
        manager.clear_cache()

        async with self.session_factory() as session:
            await session.execute(delete(Chunk).where(Chunk.world_id == world_id))
            await session.execute(delete(District).where(District.world_id == world_id))
            await session.execute(delete(WorldModification).where(WorldModification.world_id == world_id))
            for d in payload.get("districts", []):
                session.add(
                    District(
                        world_id=world_id,
                        name=d["name"],
                        district_type=d["district_type"],
                        polygon=json.dumps(d["polygon"]),
                        center_x=d["center_x"],
                        center_y=d["center_y"],
                        area=d["area"],
                    )
                )
            for c in payload.get("chunks", []):
                session.add(
                    Chunk(
                        world_id=world_id,
                        cx=c["cx"],
                        cy=c["cy"],
                        version=c["version"],
                        terrain=c["terrain"],
                    )
                )
            for m in payload.get("modifications", []):
                session.add(
                    WorldModification(
                        world_id=world_id, kind=m["kind"], payload=m["payload"]
                    )
                )
            await session.commit()

        logger.info("Monde %s restauré depuis %s", world_id, snapshot.path)
        return {
            "world_id": world_id,
            "snapshot_id": snapshot.id,
            "restored_chunks": len(payload.get("chunks", [])),
            "restored_districts": len(payload.get("districts", [])),
        }
