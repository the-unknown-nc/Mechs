"""Initialise le schéma de base de données (production PostgreSQL).

Usage : ``python -m mechs.scripts.init_db`` avec ``MECHS_DATABASE_URL`` défini.
"""

from __future__ import annotations

import asyncio

from ..config import get_settings
from ..db import Base, make_engine


async def init() -> None:
    settings = get_settings()
    engine = make_engine(settings.database_url)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    await engine.dispose()
    print(f"Schéma créé sur {settings.database_url.split('@')[-1]}")


if __name__ == "__main__":
    asyncio.run(init())
