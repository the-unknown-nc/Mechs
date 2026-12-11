# Mechs Sandbox — Moteur serveur 2D

Moteur serveur d'un immense jeu **sandbox 2D en monde ouvert persistant** : le joueur
explore librement une gigantesque ville et ses environs, construit ses méchas
pièce par pièce, les teste et répare ses composants. **Le joueur est totalement
indépendant** : tout est fait par lui, dans le monde, sans aucune intervention
d'agents autonomes.

## Règles absolues (non négociables)

Ce projet n'inclura **jamais** :

- de bots, d'IA autonomes, de personnages ou de méchas contrôlés par ordinateur ;
- de gangs, de factions ou de territoires contrôlés par une IA ;
- de marché, d'enchères, d'argent, de prix, d'achat ou de vente — aucun système
  économique sous quelque nom que ce soit ;
- de graphismes avant la fin des phases techniques (accord explicite requis).

Les zones commerciales de la carte sont de simples **décor** : aucun vendeur,
aucun commerce fonctionnel.

## État du projet — Phase A terminée

| Phase | Contenu | État |
|---|---|---|
| **A** | Architecture, backend, base de données, API, sauvegardes, chunks | ✅ Terminée et testée |
| B | Génération complète du monde (quartiers, routes, bâtiments, usines…) | 🔜 À venir |
| C | Construction des méchas (grille, catalogue, connexions) | 🔜 À venir |
| D | Physique des méchas (poids, centre de gravité, moteurs, collisions) | 🔜 À venir |
| E | Destruction, réparation, épaves, récupération | 🔜 À venir |
| F | Armes, projectiles, radars, capteurs, énergie | 🔜 À venir |
| G | Éditeur administrateur du monde, zones de test, paramètres sandbox | 🔜 À venir |
| H | Tests de bout en bout et stabilisation | 🔜 À venir |

Les graphismes ne commenceront qu'après validation explicite.

## Ce que la Phase A fait déjà

- **Monde immense reproductible** : terrain généré à la demande depuis une seed
  (bruit fractal déterministe — eau, sable, plaines, rochers, montagnes).
- **Quartiers en polygones irréguliers** : découpe BSP déterministe, noms et
  types générés (résidentiel, industriel, commercial décoratif, militaire
  abandonné, friche, zone de récupération).
- **Système de chunks** : chargement à la demande, cache LRU borné (serveur
  4 Go), flush des chunks modifiés, statistiques mémoire.
- **Persistance** : chunks modifiés, journal des modifications, quartiers,
  mondes — tout est en base ; rien n'est réinitialisé au redémarrage.
- **Sauvegardes** : snapshots JSON complets, liste et restauration à la demande,
  autosave périodique côté serveur.
- **API HTTP** : mondes, chunks (lecture/édition de tiles), quartiers,
  modifications, snapshots, paramètres sandbox administrateur.
- **WebSocket** : socle de communication pour le futur client 2D.
- **Journalisation** rotative, **gestion d'erreurs** normalisée, **26 tests
  automatisés**.

## Démarrage rapide (développement)

### Sur votre ordinateur (Kali, Debian, Ubuntu) — une commande

```bash
./start.sh
```

Au premier lancement, le script crée l'environnement virtuel et installe les
dépendances automatiquement, puis démarre le serveur :

- API : <http://127.0.0.1:8000>
- Interface de test interactive (Swagger) : <http://127.0.0.1:8000/docs>

Aucune configuration ni installation de base de données n'est nécessaire :
le serveur utilise SQLite dans `./data/mechs.db`. Pour personnaliser (port,
seed, gravité…), copiez `.env.example` vers `.env` et éditez-le.
Les lancements suivants sont immédiats. Arrêt : `Ctrl+C` (ou `./stop.sh`
si lancé en arrière-plan).

### En environnement de développement

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
pytest                            # tests
```

La base par défaut est SQLite (`./data/mechs.db`) pour le développement.
Pour la production Debian 12 + PostgreSQL, voir `docs/INSTALL.md`.

## Exemples d'API

```bash
curl -X POST localhost:8000/worlds -H 'Content-Type: application/json' \
     -d '{"name": "Mon monde", "seed": "ma-seed"}'
curl localhost:8000/worlds/<id>/chunks/0/0
curl -X PUT localhost:8000/worlds/<id>/chunks/0/0/tiles \
     -H 'Content-Type: application/json' -d '{"tiles": [[3, 4, 4]]}'
curl localhost:8000/worlds/<id>/districts
curl -X POST localhost:8000/worlds/<id>/snapshots -d '{"label": "etat-1"}'
```

Documentation complète : `docs/ARCHITECTURE.md`, `docs/INSTALL.md`,
`docs/API.md`, `docs/ROADMAP.md`.

## Contraintes serveur

Cible : Debian 12, 4 Go de RAM, sans interface graphique. Le moteur limite la
mémoire via le cache LRU de chunks, ne simule que les chunks actifs et écrit
des sauvegardes périodiques. La surveillance (stats mémoire, journaux) est
exposée par l'API (`/worlds/{id}/stats`).
