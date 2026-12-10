"""Modèles persistants du monde (Phase A).

- ``World``               : un monde (seed reproductible, paramètres).
- ``District``            : quartiers générés (polygones irréguliers).
- ``Chunk``               : terrain persisté par chunk (modifications du joueur).
- ``WorldModification``   : journal des modifications apportées au monde.
- ``Snapshot``            : métadonnées des sauvegardes complètes du monde.

Aucune table liée à une économie, des factions ou des bots : ces systèmes sont
interdits par le cahier des charges.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import BigInteger, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from .base import Base


def _uuid() -> str:
    return uuid.uuid4().hex


def _now() -> datetime:
    return datetime.now(timezone.utc)


class World(Base):
    __tablename__ = "worlds"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    name: Mapped[str] = mapped_column(String(120), unique=True)
    seed: Mapped[str] = mapped_column(String(120))
    params: Mapped[str] = mapped_column(Text, default="{}")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, onupdate=_now)


class District(Base):
    __tablename__ = "districts"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    world_id: Mapped[str] = mapped_column(ForeignKey("worlds.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(120))
    district_type: Mapped[str] = mapped_column(String(40), index=True)
    polygon: Mapped[str] = mapped_column(Text)
    center_x: Mapped[float] = mapped_column(Float)
    center_y: Mapped[float] = mapped_column(Float)
    area: Mapped[float] = mapped_column(Float)


class Chunk(Base):
    __tablename__ = "chunks"

    world_id: Mapped[str] = mapped_column(
        ForeignKey("worlds.id", ondelete="CASCADE"), primary_key=True
    )
    cx: Mapped[int] = mapped_column(Integer, primary_key=True)
    cy: Mapped[int] = mapped_column(Integer, primary_key=True)
    version: Mapped[int] = mapped_column(Integer, default=0)
    terrain: Mapped[str] = mapped_column(Text)


class WorldModification(Base):
    __tablename__ = "world_modifications"

    id: Mapped[int] = mapped_column(
        BigInteger().with_variant(Integer, "sqlite"), primary_key=True, autoincrement=True
    )
    world_id: Mapped[str] = mapped_column(ForeignKey("worlds.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(40), index=True)
    payload: Mapped[str] = mapped_column(Text, default="{}")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class Snapshot(Base):
    __tablename__ = "snapshots"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    world_id: Mapped[str] = mapped_column(ForeignKey("worlds.id", ondelete="CASCADE"), index=True)
    label: Mapped[str] = mapped_column(String(120))
    path: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
