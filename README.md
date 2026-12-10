# Mechs

Moteur de simulation et backend pour un **jeu de méchas 2D en monde ouvert persistant**.
Le monde vit en permanence sur le serveur : les gangs IA se combattent, conquièrent des
quartiers, récupèrent des épaves, construisent des méchas et font évoluer l'économie,
même quand personne n'est connecté.

**Phase actuelle : moteur + backend + première version du client 2D.**

## Client 2D (première version)

Client indépendant (`client/`, pygame-ce) qui affiche l'état du serveur :

- Vue de dessus, caméra libre : zoom du bloc de composant à la carte entière
  (ancré sur la souris), pan, suivi d'un méca (`F`), sélection au clic
- Méchas rendus **bloc par bloc** (couleur par catégorie, assombris selon
  l'état des composants), épaves, missiles en vol, territoires colorés,
  routes, POI, noms des quartiers
- **Éditeur de méchas** (`E`) : grille, palette du catalogue, achat de pièces
  (`B`), construction (`ENTREE`) — les pièces physiques de l'inventaire sont
  consommées côté serveur
- HUD : temps monde, zoom, PV/état de la sélection

Détails d'installation et de déploiement : [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md).

```bash
pip install -e ".[client]"
python -m client.app --server http://IP_SERVEUR:8000 --token "ton-token"
```

## Ce qui est implémenté

| Domaine | État |
|---|---|
| Catalogue de composants extensible (30+ composants, 9 catégories) | ✅ testé |
| Méchas construits bloc par bloc (grille, chevauchements, énergie, masse) | ✅ testé |
| Plans vs pièces physiques (une pièce = un seul méca, état réel conservé) | ✅ testé |
| États de composants (intact → détruit) avec efficacité dégradée | ✅ testé |
| Génération de carte seedée, quartiers polygonaux (Voronoi), routes, connexité | ✅ testé |
| Combat détaillé : détection, déplacement, tirs, dégâts par composant, neutralisation | ✅ testé |
| Missiles guidés pas-à-pas + interception anti-missiles (canons AA) | ✅ testé |
| Combat abstrait (zones éloignées), résultat définitif jamais re-tiré | ✅ testé |
| Épaves : TTL exact de 60 s, état exact des pièces, capacité de transport | ✅ testé |
| Récupération jamais prioritaire sur le combat | ✅ testé |
| Gangs IA : 9 traits combinables, revenus, réparations, construction, conquêtes, mémoire | ✅ testé |
| Économie : marché dynamique (offre/demande), budgets, enchères anonymes | ✅ testé |
| Bot Workshop : plans validés/testés obligatoires pour les factions | ✅ testé |
| Persistance : snapshots JSON atomiques, reprise exacte après redémarrage | ✅ testé |
| LOD : simulation détaillée près du joueur, abstraite ailleurs, états préservés | ✅ testé |
| API d'administration + WebSocket client | ✅ testé |
| Phase G : regénération sélective (terrain, POI, ressources, quartiers, gangs, territoires, bases) | ✅ testé |
| Phase G : duplication de mondes, reset contrôlé (config validée), simulation de test sur copie | ✅ testé |
| Phase G : prévisualisation (territoires colorés, zones disputées) | ✅ testé |
| Missions joueur (chasse, récupération, exploration) + réputation | ✅ testé |
| Renforts : les quartiers menacés appellent la base, qui envoie des mécas | ✅ testé |
| Points de récupération exploités : stocks suivis, épuisement, reconstitution | ✅ testé |
| Authentification API par token (MECHS_ADMIN_TOKEN) | ✅ testé |
| Test de charge : 200 mécas / 10 gangs / 60 quartiers — 0,4 ms/tick, 34 Mo RSS | ✅ mesuré |

## Installation

```bash
# Debian 12 (serveur 4 Go RAM, sans interface graphique)
sudo apt install python3 python3-venv python3-pip git
git clone <ce dépôt> && cd Mechs
python3 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
```

## Démarrer le serveur

```bash
# Monde vivant en continu (tourne même sans client connecté)
MECHS_AUTOTICK=1 uvicorn mechs.server:app --host 0.0.0.0 --port 8000

# Ouvrir le port pour le client (à adapter à votre pare-feu)
sudo ufw allow 8000/tcp
```

Le client graphique (à venir, après votre autorisation) se connectera via :
- `GET  /world/state` — état du monde
- `GET  /world/map` — carte complète (quartiers, routes, ressources)
- `WS   /ws` — flux d'état temps réel

**Authentification** : définissez `MECHS_ADMIN_TOKEN` pour protéger toutes les
actions d'administration et d'écriture (en-tête `X-Admin-Token: <token>`) —
indispensable avant d'ouvrir le port. Les lectures d'état restent ouvertes
pour le client.

```bash
MECHS_AUTOTICK=1 MECHS_ADMIN_TOKEN="votre-secret" uvicorn mechs.server:app --host 0.0.0.0 --port 8000
```

## Administration du monde

```bash
# Créer un monde (seed reproductible)
curl -X POST localhost:8000/admin/world -H 'Content-Type: application/json' \
     -d '{"seed": 42, "n_districts": 24}'

# Définir un plan de méca (Bot Workshop)
curl -X POST localhost:8000/admin/blueprints -H 'Content-Type: application/json' \
     -d '{"id": "bp-1", "name": "Sentinelle", "layout": [{"def_id": "autocannon", "x": 0, "y": 0}, ...],
          "tested": true, "validated": true}'

# Créer un gang avec plusieurs traits combinables
curl -X POST localhost:8000/admin/gangs -H 'Content-Type: application/json' \
     -d '{"name": "Forgerons", "traits": ["aggressive", "organised"], "budget": 20000}'

# Affecter un plan validé à un gang
curl -X POST localhost:8000/admin/gangs/<gang_id>/blueprint/bp-1

# Attribuer un quartier
curl -X POST localhost:8000/admin/territory -H 'Content-Type: application/json' \
     -d '{"district_id": "d000", "owner": "<gang_id>"}'

# Avancer la simulation manuellement (sans MECHS_AUTOTICK)
curl -X POST localhost:8000/admin/tick -H 'Content-Type: application/json' -d '{"count": 120}'

# Sauvegarder / charger / pause / reprise
curl -X POST localhost:8000/admin/world/save   -d '{"path": "data/world.json"}' -H 'Content-Type: application/json'
curl -X POST localhost:8000/admin/world/load   -d '{"path": "data/world.json"}' -H 'Content-Type: application/json'
curl -X POST localhost:8000/admin/world/pause
curl -X POST localhost:8000/admin/world/resume

# Regénérer uniquement un aspect (terrain | resources | pois | districts | gangs | territories | bases)
curl -X POST localhost:8000/admin/world/regenerate -H 'Content-Type: application/json' \
     -d '{"what": "gangs", "seed": 7}'

# Valider la configuration, puis réinitialiser dessus plus tard
curl -X POST localhost:8000/admin/world/commit-config
curl -X POST localhost:8000/admin/world/reset

# Dupliquer le monde et basculer dessus
curl -X POST localhost:8000/admin/world/duplicate -H 'Content-Type: application/json' -d '{"world_id": "world-2"}'
curl -X POST localhost:8000/admin/world/switch    -H 'Content-Type: application/json' -d '{"world_id": "world-2"}'

# Simuler 2 jours sur une copie (le vrai monde n'est pas modifié)
curl -X POST localhost:8000/admin/simulate-test -H 'Content-Type: application/json' -d '{"days": 2}'

# Prévisualisation (territoires colorés, zones disputées)
curl localhost:8000/admin/preview

# Missions joueur
curl localhost:8000/missions
curl -X POST localhost:8000/missions/<id>/accept
```

Documentation technique complète : [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Tests

```bash
python -m pytest tests/ -q
# 107 tests, ~2 s : reproductibilité des seeds, combat, missiles, épaves, économie,
# conquêtes, missions, administration, POI, renforts, auth, persistance, cohérence
# LOD, API, client (caméra, éditeur, polling, rendu headless).
```

## Décisions techniques importantes

- **Python + FastAPI + WebSocket** : conforme à votre architecture proposée.
- **Pas de PostgreSQL** : assumé. L'état du monde tient en quelques Mo de JSON ;
  les snapshots atomiques sont fiables, lisibles, copiables, et ne consomment
  rien en permanence — sur un serveur 4 Go, c'est le bon choix. Mesuré : 200
  mécas / 10 gangs / 60 quartiers = 0,4 ms/tick et 34 Mo RSS
  (`benchmarks/load_test.py`).
- **RNG dérivé de la seed** : chaque tirage aléatoire du moteur dérive de
  `(seed, tick, purpose)` — un monde rejoué depuis la même seed et le même
  état produit les mêmes décisions, et aucun combat abstrait n'est re-tiré.

## Prochaine étape (bloquée sur votre autorisation)

Le client graphique 2D (sprites, caméra/zoom, éditeur de méchas, rendu des
combats) **ne sera pas commencé sans votre accord explicite**, conformément
aux règles du cahier des charges.
