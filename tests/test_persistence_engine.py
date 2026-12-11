"""Persistance et sauvegardes : cycle de vie complet via les services."""

from __future__ import annotations

import pytest

from mechs.persistence.backups import BackupManager
from mechs.world import WorldService

from conftest import make_settings


@pytest.fixture
def small_settings(tmp_path) -> Settings:
    settings = make_settings(tmp_path)
    settings.world_size_chunks = 2
    settings.chunk_size = 8
    return settings


async def _make_services(settings):
    from mechs.db import make_engine, make_sessionmaker
    from mechs.db.models import Base

    engine = make_engine(settings.database_url)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    session_factory = make_sessionmaker(engine)
    worlds = WorldService(session_factory, settings)
    backups = BackupManager(session_factory, settings, worlds)
    return engine, worlds, backups


async def test_flush_survives_service_restart(small_settings, tmp_path):
    engine, worlds, _ = await _make_services(small_settings)
    world = await worlds.create_world("Persistant", seed="seed-p")
    manager = worlds.chunk_manager(world)
    await manager.set_tiles(0, 0, [[0, 0, 3], [7, 7, 4]])
    await worlds.flush_world(world.id)
    await engine.dispose()

    engine2, worlds2, _ = await _make_services(small_settings)
    world2 = await worlds2.get_world(world.id)
    chunk = await worlds2.chunk_manager(world2).get_chunk(0, 0)
    assert chunk.terrain[0][0] == 3
    assert chunk.terrain[7][7] == 4
    await engine2.dispose()


async def test_snapshot_and_restore_via_services(small_settings, tmp_path):
    engine, worlds, backups = await _make_services(small_settings)
    world = await worlds.create_world("Sauvegardé", seed="seed-s")
    manager = worlds.chunk_manager(world)
    await manager.set_tiles(0, 0, [[1, 1, 4]])

    snapshot = await backups.create_snapshot(world.id, "etat-1")
    assert snapshot.path.startswith(str(small_settings.backup_dir))

    await manager.set_tiles(0, 0, [[2, 2, 0]])
    await worlds.flush_world(world.id)

    result = await backups.restore_snapshot(world.id, snapshot.id)
    assert result["restored_chunks"] == 1

    world_reloaded = await worlds.get_world(world.id)
    chunk = await worlds.chunk_manager(world_reloaded).get_chunk(0, 0)
    assert chunk.terrain[1][1] == 4
    assert chunk.terrain[2][2] != 0 or chunk.terrain[2][2] == 2

    listed = await backups.list_snapshots(world.id)
    assert [s.id for s in listed] == [snapshot.id]
    await engine.dispose()


async def test_world_modifications_journal(small_settings, tmp_path):
    engine, worlds, _ = await _make_services(small_settings)
    world = await worlds.create_world("Journal", seed="seed-j")
    await worlds.set_tiles(world.id, 0, 0, [[0, 0, 2]])
    await worlds.set_tiles(world.id, 0, 0, [[1, 1, 2]])
    mods = await worlds.list_modifications(world.id)
    assert len(mods) == 2
    assert all(m.kind == "terrain_tiles" for m in mods)
    await engine.dispose()
