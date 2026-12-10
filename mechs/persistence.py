"""Persistance : snapshots JSON atomiques, reprise exacte après redémarrage.

La persistance repose sur des snapshots atomiques (écriture dans un fichier
temporaire puis renommage) : aucun état à moitié écrit ne peut être chargé.
Un adaptateur PostgreSQL viendra se brancher sur les mêmes to_dict/from_dict.
"""

from __future__ import annotations

import json
import os
import tempfile

from .world import World


def world_to_json(world: World) -> str:
    return json.dumps(world.to_dict(), sort_keys=True, separators=(",", ":"))


def world_from_json(data: str) -> World:
    return World.from_dict(json.loads(data))


def save_to_file(world: World, path: str) -> str:
    directory = os.path.dirname(os.path.abspath(path)) or "."
    os.makedirs(directory, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".mechs-", suffix=".json", dir=directory)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(world_to_json(world))
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise
    return path


def load_from_file(path: str) -> World:
    with open(path, "r", encoding="utf-8") as f:
        return world_from_json(f.read())
