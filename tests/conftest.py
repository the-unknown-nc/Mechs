from __future__ import annotations

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

from mechs.api.app import create_app
from mechs.config import Settings


def make_settings(tmp_path) -> Settings:
    settings = Settings(
        database_url=f"sqlite+aiosqlite:///{tmp_path}/test.db",
        data_dir=str(tmp_path),
        backup_dir=str(tmp_path / "backups"),
        log_dir=str(tmp_path / "logs"),
        autosave_seconds=3600,
        _env_file=None,
    )
    settings.world_size_chunks = 4
    return settings


@pytest_asyncio.fixture
async def app(tmp_path):
    application = create_app(make_settings(tmp_path))
    async with application.router.lifespan_context(application):
        yield application


@pytest_asyncio.fixture
async def client(app):
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        yield ac


@pytest_asyncio.fixture
async def world(client):
    response = await client.post("/worlds", json={"name": "Monde Test", "seed": "seed-test-123"})
    assert response.status_code == 201, response.text
    return response.json()
