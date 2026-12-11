"""Chunks : chargement à la demande, édition, flush, cache LRU."""

from __future__ import annotations

import pytest
from sqlalchemy import select

from mechs.config import Settings
from mechs.db import make_engine, make_sessionmaker
from mechs.db.models import Base, Chunk, World
from mechs.errors import ValidationError
from mechs.world.chunks import ChunkCoord, ChunkManager, decode_terrain, encode_terrain
from mechs.world.terrain import TerrainGenerator

from conftest import make_settings


@pytest.fixture
def two_by_two_settings(tmp_path) -> Settings:
    settings = make_settings(tmp_path)
    settings.world_size_chunks = 4
    settings.chunk_size = 8
    settings.max_cached_chunks = 2
    return settings


@pytest.fixture
async def db(two_by_two_settings):
    engine = make_engine(two_by_two_settings.database_url)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    session_factory = make_sessionmaker(engine)
    async with session_factory() as session:
        for world_id in ("w1", "w2", "w3", "w4", "w5"):
            session.add(World(id=world_id, name=world_id, seed=f"seed-{world_id}"))
        await session.commit()
    yield session_factory
    await engine.dispose()


async def test_chunk_generation_and_persistence_roundtrip(two_by_two_settings, db):
    manager = ChunkManager("w1", "seed-rt", db, two_by_two_settings)
    chunk = await manager.get_chunk(0, 0)
    original = encode_terrain(chunk.terrain)
    await manager.set_tiles(0, 0, [[2, 3, 4], [5, 5, 1]])
    assert chunk.dirty
    assert await manager.flush() == 1
    assert not chunk.dirty

    reloaded = ChunkManager("w1", "seed-rt", db, two_by_two_settings)
    other = await reloaded.get_chunk(0, 0)
    assert encode_terrain(other.terrain) != original
    assert other.terrain[3][2] == 4
    assert other.terrain[5][5] == 1
    assert other.version == 1


async def test_unmodified_chunk_is_not_persisted(two_by_two_settings, db):
    manager = ChunkManager("w2", "seed-clean", db, two_by_two_settings)
    await manager.get_chunk(1, 1)
    assert await manager.flush() == 0
    async with db() as session:
        result = await session.execute(select(Chunk))
        assert list(result.scalars()) == []


async def test_chunk_out_of_bounds_rejected(two_by_two_settings, db):
    manager = ChunkManager("w3", "seed-bounds", db, two_by_two_settings)
    with pytest.raises(ValidationError):
        await manager.get_chunk(99, 0)


async def test_tile_edit_out_of_chunk_rejected(two_by_two_settings, db):
    manager = ChunkManager("w4", "seed-oob", db, two_by_two_settings)
    with pytest.raises(ValidationError):
        await manager.set_tiles(0, 0, [[50, 0, 2]])
    with pytest.raises(ValidationError):
        await manager.set_tiles(0, 0, [[0, 0, 99]])


async def test_lru_evicts_clean_chunks_only(two_by_two_settings, db):
    two_by_two_settings.max_cached_chunks = 1
    manager = ChunkManager("w5", "seed-lru", db, two_by_two_settings)
    await manager.get_chunk(0, 0)
    await manager.get_chunk(0, 1)
    assert len(manager._cache) == 1

    manager2 = ChunkManager("w5", "seed-lru", db, two_by_two_settings)
    await manager2.get_chunk(0, 0)
    await manager2.set_tiles(0, 0, [[0, 0, 1]])
    await manager2.get_chunk(1, 0)
    dirty_chunk = manager2._cache.get(ChunkCoord(0, 0))
    assert dirty_chunk is not None and dirty_chunk.dirty, "Le chunk sale doit rester en cache"
    assert len(manager2._cache) <= 2

    await manager2.flush()
    await manager2.get_chunk(1, 1)
    assert len(manager2._cache) <= 1, "Après flush, le cache respecte la limite"


def test_terrain_roundtrip_decode():
    gen = TerrainGenerator("s", 256)
    grid = gen.generate_chunk(0, 0, 8)
    assert decode_terrain(encode_terrain(grid), 8) == grid
