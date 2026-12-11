# Architecture technique — Phase A

## Vue d'ensemble

```
Client 2D (futur, soumis à autorisation)      ← graphismes, caméra, éditeur
        │  HTTP + WebSocket
┌───────▼────────────────────────────────┐
│  FastAPI (mechs/api)                   │
│  routes mondes / chunks / snapshots    │
├────────────────────────────────────────┤
│  Services (mechs/world, persistence)   │
│  WorldService · ChunkManager · Backups │
├────────────────────────────────────────┤
│  Génération (mechs/world)              │
│  seed déterministe · terrain · quartiers│
├────────────────────────────────────────┤
│  SQLAlchemy async (mechs/db)           │
│  PostgreSQL (prod) / SQLite (dev)      │
└────────────────────────────────────────┘
```

## Modules

| Module | Rôle |
|---|---|
| `mechs/config.py` | Réglages via variables `MECHS_*` (DB, monde, mémoire, sandbox). |
| `mechs/errors.py` | Hiérarchie d'erreurs + enveloppe JSON uniforme. |
| `mechs/logging_setup.py` | Journal rotatif fichier + console. |
| `mechs/db/models.py` | `World`, `District`, `Chunk`, `WorldModification`, `Snapshot`. |
| `mechs/world/seed.py` | Graines déterministes (blake2b) par domaine de génération. |
| `mechs/world/terrain.py` | Bruit fractal de valeur → type de tile par coordonnée. |
| `mechs/world/districts.py` | Découpe BSP de la ville en polygones irréguliers. |
| `mechs/world/chunks.py` | Cache LRU, génération à la demande, édition, flush. |
| `mechs/world/world.py` | Orchestration : mondes, quartiers, modifications, stats. |
| `mechs/persistence/backups.py` | Snapshots JSON (export/restore). |
| `mechs/api/app.py` | Application FastAPI, cycle de vie, autosave, WebSocket. |

## Cycle d'un chunk

1. **Demande** (`GET /worlds/{id}/chunks/{cx}/{cy}`) → cache → base → génération.
2. Un chunk **jamais modifié** n'occupe aucune place en base : il est toujours
   régénérable depuis la seed (économie de stockage et de RAM).
3. **Édition** (`PUT .../tiles`) → chunk marqué « sale », jamais évincé du cache.
4. **Flush** (manuel, autosave 30 s, ou avant snapshot) → écriture en base,
   incrément de version.
5. **Éviction LRU** : seuls les chunks propres sont évincés ; la limite est
   configurable (`MECHS_MAX_CACHED_CHUNKS`, 256 par défaut ≈ quelques Mo).

## Déterminisme

Toute génération dérive sa graine de `stable_seed(seed_monde, domaine, …)`
(blake2b, indépendant du hash randomisé de Python). Chaque domaine (terrain,
quartiers, futurs bâtiments, routes) possède sa propre clé : un domaine peut
être **régénéré seul** sans modifier les autres (exigence Phase B/G).

## Persistance

- SQLite en développement (fichier `data/mechs.db`), PostgreSQL en production.
- Aucune réinitialisation automatique : les modifications du joueur (tiles,
  futures constructions) sont des lignes en base.
- Les snapshots (`backups/*.json`) contiennent monde + quartiers + chunks
  persistés + journal ; la restauration remplace l'état courant.
- Reprise après panne : au démarrage, le serveur relit la base ; au shutdown,
  un flush final est tenté.

## Budget mémoire (serveur 4 Go)

- Cache de chunks borné : `max_cached_chunks × chunk_size²` valeurs (256 × 4096
  ≈ 1 Mo de terrain par monde chargé, ordre de grandeur).
- Terrain stocké en base : 1 caractère par tile (4 096 octets/chunk).
- Les calculs physiques à venir (Phases D–F) ne porteront que sur les chunks
  actifs.

## Sécurité des règles du projet

Le code n'a **aucun** module d'économie, de faction ou d'IA autonome ; un test
(`test_settings_defaults_have_no_economy`) garantit qu'aucun paramètre de ce
type n'apparaît dans la configuration.
