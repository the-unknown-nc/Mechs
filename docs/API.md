# API — Phase A

Base : `http://<serveur>:8000` · Toutes les réponses d'erreur :
`{"error": {"code", "message", "details"}}`.

## Santé

| Méthode | Route | Description |
|---|---|---|
| GET | `/health` | État du serveur. |

## Mondes

| Méthode | Route | Description |
|---|---|---|
| POST | `/worlds` | Crée un monde `{name, seed?, params?}`. Seed reproductible. |
| GET | `/worlds` | Liste des mondes. |
| GET | `/worlds/{id}` | Détail d'un monde. |
| DELETE | `/worlds/{id}` | Supprime un monde et ses données. |

## Quartiers (polygones irréguliers)

| Méthode | Route | Description |
|---|---|---|
| GET | `/worlds/{id}/districts` | Quartiers : nom, type, polygone, centre, aire. |

Types : `residential`, `industrial`, `commercial_decor` (décor uniquement —
aucun commerce fonctionnel), `military_abandoned`, `wasteland`,
`recovery_zone`.

## Chunks et terrain

Terrain encodé sur l'alphabet `~ , . o ^`
(eau, plaine, sable, rocher, montagne — index = `TERRAIN_CHARS`), 1 caractère
par tile, ordre ligne par ligne, chunk 64×64 par défaut.

| Méthode | Route | Description |
|---|---|---|
| GET | `/worlds/{id}/chunks/{cx}/{cy}` | Charge (ou génère) un chunk. |
| PUT | `/worlds/{id}/chunks/{cx}/{cy}/tiles` | Édite des tiles `[[x, y, terrain], …]`. |
| POST | `/worlds/{id}/flush` | Écrit les chunks sales en base. |
| GET | `/worlds/{id}/stats` | Cache, chunks sales, mémoire estimée. |
| GET | `/worlds/{id}/modifications` | Journal des modifications. |

## Sauvegardes

| Méthode | Route | Description |
|---|---|---|
| POST | `/worlds/{id}/snapshots` | Crée un snapshot `{label}` (flush inclus). |
| GET | `/worlds/{id}/snapshots` | Liste des snapshots. |
| POST | `/worlds/{id}/snapshots/{sid}/restore` | Restaure l'état du snapshot. |

## Paramètres sandbox (administrateur)

| Méthode | Route | Description |
|---|---|---|
| GET | `/sandbox/settings` | Gravité, multiplicateurs de dégâts/résistance, abondance. |
| PATCH | `/sandbox/settings` | Modifie ces paramètres à chaud. |

## WebSocket

| Route | Description |
|---|---|
| `ws://…/ws/{world_id}` | Socle client : message `welcome` puis écho. Sera étendu pour le client 2D (après autorisation). |

## Codes d'erreur

| Code | HTTP | Quand |
|---|---|---|
| `not_found` | 404 | Monde/snapshot inconnu. |
| `conflict` | 409 | Nom de monde déjà pris. |
| `validation_error` | 422 | Chunk hors limites, tile invalide, paramètre incorrect. |
| `storage_error` | 500 | Échec d'écriture/lecture de snapshot. |
| `internal_error` | 500 | Erreur inattendue (journalisée). |
