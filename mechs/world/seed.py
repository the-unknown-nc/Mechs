"""Génération procédurale déterministe.

Chaque sous-système (terrain, quartiers, futurs bâtiments, routes…) dérive son
propre générateur aléatoire de la seed du monde et d'une clé de domaine, ce qui
permet de régénérer un élément indépendamment des autres sans jamais changer le
résultat (exigence de reproductibilité de la carte).
"""

from __future__ import annotations

import hashlib
import random


def stable_seed(*parts: object) -> int:
    """Graine entière stable, indépendante du hash randomisé de Python."""
    raw = ":".join(str(p) for p in parts).encode("utf-8")
    digest = hashlib.blake2b(raw, digest_size=8).digest()
    return int.from_bytes(digest, "big") & 0x7FFF_FFFF_FFFF_FFFF


def rng_for(*parts: object) -> random.Random:
    """Générateur aléatoire déterministe pour un domaine donné."""
    return random.Random(stable_seed(*parts))
