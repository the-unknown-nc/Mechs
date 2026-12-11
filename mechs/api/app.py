"""API FastAPI du serveur (Phase A).

Endpoints du monde, des chunks, des sauvegardes et des paramètres sandbox.
Le WebSocket est un socle minimal : il sera étendu quand le client 2D sera
autorisé (aucun graphisme n'est développé avant la fin des phases techniques).
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from pydantic import BaseModel, Field

from ..config import Settings
from ..db import Base, make_engine, make_sessionmaker
from ..errors import NotFoundError, ValidationError, register_error_handlers
from ..logging_setup import setup_logging
from ..persistence.backups import BackupManager
from ..world import WorldService
from ..world.terrain import TERRAIN_CHARS

logger = logging.getLogger(__name__)


class WorldCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    seed: str | None = Field(default=None, max_length=120)
    params: dict = Field(default_factory=dict)


class TilesUpdate(BaseModel):
    tiles: list[list[int]] = Field(min_length=1, max_length=4096)


class SnapshotCreate(BaseModel):
    label: str = Field(min_length=1, max_length=120)


class SandboxSettingsUpdate(BaseModel):
    gravity: float | None = None
    damage_multiplier: float | None = None
    material_resistance_multiplier: float | None = None
    resource_abundance: float | None = None


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings()
    setup_logging(settings.log_dir, settings.log_level)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        engine = make_engine(settings.database_url)
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        session_factory = make_sessionmaker(engine)
        app.state.engine = engine
        app.state.session_factory = session_factory
        app.state.settings = settings
        app.state.worlds = WorldService(session_factory, settings)
        app.state.backups = BackupManager(session_factory, settings, app.state.worlds)

        async def autosave_loop():
            while True:
                await asyncio.sleep(settings.autosave_seconds)
                try:
                    saved = await app.state.worlds.flush_all()
                    if saved:
                        logger.info("Sauvegarde périodique: %d chunks", saved)
                except Exception:
                    logger.exception("Échec de la sauvegarde périodique")

        task = asyncio.create_task(autosave_loop())
        logger.info("Serveur démarré (base=%s)", settings.database_url.split("@")[-1])
        try:
            yield
        finally:
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task
            try:
                await app.state.worlds.flush_all()
            finally:
                await engine.dispose()

    app = FastAPI(
        title="Mechs Sandbox — Moteur serveur",
        version="0.1.0",
        description=(
            "Moteur du jeu sandbox 2D de méchas. Sans bots, sans IA autonome, "
            "sans faction, sans marché, sans argent."
        ),
        lifespan=lifespan,
    )
    register_error_handlers(app)

    # ------------------------------------------------------------- santé

    @app.get("/health")
    async def health() -> dict:
        return {"status": "ok", "version": app.version}

    # ------------------------------------------------------------- mondes

    @app.post("/worlds", status_code=201)
    async def create_world(body: WorldCreate) -> dict:
        world = await app.state.worlds.create_world(body.name, body.seed, body.params)
        return _world_payload(world)

    @app.get("/worlds")
    async def list_worlds() -> list[dict]:
        return [_world_payload(w) for w in await app.state.worlds.list_worlds()]

    @app.get("/worlds/{world_id}")
    async def get_world(world_id: str) -> dict:
        return _world_payload(await app.state.worlds.get_world(world_id))

    @app.delete("/worlds/{world_id}", status_code=204)
    async def delete_world(world_id: str) -> None:
        await app.state.worlds.delete_world(world_id)

    # ------------------------------------------------------------- quartiers

    @app.get("/worlds/{world_id}/districts")
    async def list_districts(world_id: str) -> list[dict]:
        return [
            {
                "id": d.id,
                "name": d.name,
                "district_type": d.district_type,
                "polygon": json.loads(d.polygon),
                "center": [d.center_x, d.center_y],
                "area": d.area,
            }
            for d in await app.state.worlds.list_districts(world_id)
        ]

    # ------------------------------------------------------------- chunks

    @app.get("/worlds/{world_id}/chunks/{cx}/{cy}")
    async def get_chunk(world_id: str, cx: int, cy: int) -> dict:
        manager = await app.state.worlds.get_chunk(world_id, cx, cy)
        chunk = await manager.get_chunk(cx, cy)

        return {
            "world_id": world_id,
            "cx": cx,
            "cy": cy,
            "version": chunk.version,
            "dirty": chunk.dirty,
            "size": app.state.settings.chunk_size,
            "terrain_chars": TERRAIN_CHARS,
            "terrain": "".join(
                TERRAIN_CHARS[t] for row in chunk.terrain for t in row
            ),
        }

    @app.put("/worlds/{world_id}/chunks/{cx}/{cy}/tiles")
    async def set_tiles(world_id: str, cx: int, cy: int, body: TilesUpdate) -> dict:
        for tile in body.tiles:
            if len(tile) != 3:
                raise ValidationError("Chaque tile doit être [x, y, terrain]")
        return await app.state.worlds.set_tiles(world_id, cx, cy, body.tiles)

    @app.post("/worlds/{world_id}/flush")
    async def flush_world(world_id: str) -> dict:
        written = await app.state.worlds.flush_world(world_id)
        return {"world_id": world_id, "chunks_written": written}

    @app.get("/worlds/{world_id}/stats")
    async def world_stats(world_id: str) -> dict:
        return await app.state.worlds.stats(world_id)

    # ---------------------------------------------------------- modifications

    @app.get("/worlds/{world_id}/modifications")
    async def list_modifications(world_id: str, limit: int = 100) -> list[dict]:
        if not 1 <= limit <= 1000:
            raise ValidationError("limit doit être compris entre 1 et 1000")
        mods = await app.state.worlds.list_modifications(world_id, limit)
        return [
            {"id": m.id, "kind": m.kind, "payload": m.payload, "created_at": m.created_at.isoformat()}
            for m in mods
        ]

    # ----------------------------------------------------------- sauvegardes

    @app.post("/worlds/{world_id}/snapshots", status_code=201)
    async def create_snapshot(world_id: str, body: SnapshotCreate) -> dict:
        snapshot = await app.state.backups.create_snapshot(world_id, body.label)
        return _snapshot_payload(snapshot)

    @app.get("/worlds/{world_id}/snapshots")
    async def list_snapshots(world_id: str) -> list[dict]:
        return [_snapshot_payload(s) for s in await app.state.backups.list_snapshots(world_id)]

    @app.post("/worlds/{world_id}/snapshots/{snapshot_id}/restore")
    async def restore_snapshot(world_id: str, snapshot_id: str) -> dict:
        return await app.state.backups.restore_snapshot(world_id, snapshot_id)

    # ------------------------------------------------------- sandbox (admin)

    @app.get("/sandbox/settings")
    async def get_sandbox_settings() -> dict:
        s: Settings = app.state.settings
        return {
            "gravity": s.gravity,
            "damage_multiplier": s.damage_multiplier,
            "material_resistance_multiplier": s.material_resistance_multiplier,
            "resource_abundance": s.resource_abundance,
        }

    @app.patch("/sandbox/settings")
    async def update_sandbox_settings(body: SandboxSettingsUpdate) -> dict:
        s: Settings = app.state.settings
        for field_name, value in body.model_dump(exclude_none=True).items():
            setattr(s, field_name, value)
        return await get_sandbox_settings()

    # -------------------------------------------------------------- websocket

    @app.websocket("/ws/{world_id}")
    async def websocket_endpoint(websocket: WebSocket, world_id: str) -> None:
        await websocket.accept()
        try:
            world = await app.state.worlds.get_world(world_id)
        except NotFoundError:
            await websocket.send_json({"type": "error", "message": "Monde inconnu"})
            await websocket.close(code=4404)
            return
        await websocket.send_json({"type": "welcome", "world_id": world.id, "seed": world.seed})
        try:
            while True:
                message = await websocket.receive_json()
                await websocket.send_json({"type": "echo", "payload": message})
        except WebSocketDisconnect:
            logger.info("Client WebSocket déconnecté du monde %s", world_id)

    return app


def _world_payload(world) -> dict:
    return {
        "id": world.id,
        "name": world.name,
        "seed": world.seed,
        "params": json.loads(world.params),
        "created_at": world.created_at.isoformat(),
    }


def _snapshot_payload(snapshot) -> dict:
    return {
        "id": snapshot.id,
        "world_id": snapshot.world_id,
        "label": snapshot.label,
        "created_at": snapshot.created_at.isoformat(),
    }
