# Architecture technique

## Vue d'ensemble

```
┌────────────────────────────── Serveur Debian 12 (4 Go RAM) ──────────────────────────────┐
│                                                                                          │
│  mechs/engine.py  ─ Simulation (ticks 1 s)                                                │
│    ├─ LOD détaillé  : autour de world.focus (joueur) → combat.py detailed_step            │
│    ├─ LOD abstrait  : ailleurs → déplacements pas à pas + combats abstraits enregistrés   │
│    ├─ factions.py   : IA des gangs (toutes les 60 s)                                      │
│    ├─ economy.py    : marché, enchères                                                    │
│    └─ épaves TTL 60 s, événements journalisés                                            │
│                                                                                          │
│  mechs/server.py  ─ FastAPI : /admin/* (monde, gangs, plans, territoires)                 │
│                      /market/*, /auctions/*, GET /world/state, GET /world/map, WS /ws     │
│                                                                                          │
│  mechs/persistence.py ─ snapshots JSON atomiques (tmp + os.replace)                       │
└──────────────────────────────────────────────────────────────────────────────────────────┘
                                        │  WebSocket + REST (état uniquement, zéro rendu)
                              ┌─────────┴─────────┐
                              │  Client 2D (futur) │ sprites, caméra, zoom, UI, éditeur
                              └────────────────────┘
```

Le serveur ne fait **aucun rendu graphique**. Il simule, persiste et diffuse l'état.

## Modules

| Module | Responsabilité |
|---|---|
| `mechs/config.py` | Toutes les constantes paramétrables (TTL épave, intervalles, seuils) |
| `mechs/catalog.py` | Catalogue de composants extensible (`register()`), états et efficacité |
| `mechs/mecha.py` | `PartInstance` (pièce physique, état réel), `Mecha` (grille, stats, historique), `Blueprint` (plan) |
| `mechs/world.py` | Génération seedée (Voronoi), `District`, `World` (état global) |
| `mechs/combat.py` | Combat détaillé, combat abstrait, épaves, récupération |
| `mechs/factions.py` | Gangs, traits combinables, décisions, conquêtes, mémoire |
| `mechs/economy.py` | Marché (indices par catégorie), enchères anonymes avec séquestre |
| `mechs/engine.py` | Boucle de simulation, LOD, événements |
| `mechs/persistence.py` | Snapshots JSON atomiques, reprise exacte |
| `mechs/server.py` | API d'administration + WebSocket |

## Distinction plan / pièces physiques

- `Blueprint` : disposition uniquement (`[{def_id, x, y}]`), validable/testable.
- `PartInstance` : pièce physique unique (uid), avec `hp` propre. Montée sur un
  seul méca (`mounted_on`), conservée endommagée au démontage, jamais restaurée
  implicitement. Construire un exemplaire d'un plan consomme de vraies pièces.
- `Blueprint.build(pool)` consomme le pool en privilégiant les pièces les mieux
  conservées et lève `InsufficientParts` sinon.

## États des composants

`intact (≥85 %) → light (≥60 %) → damaged (≥35 %) → heavy (>0) → destroyed (0)`.
L'efficacité (1.0 / 0.75 / 0.5 / 0.25 / 0) multiplie les caractéristiques du
composant : vitesse, précision, portée de détection, cadence… Un lance-missiles
détruit est inutilisable ; un méca sans aucune arme fonctionnelle est
**neutralisé** (condition de victoire de base, extensible dans `combat.py`).

## Simulation à deux niveaux (LOD)

- **Près du joueur** (`world.focus`) : `combat.detailed_step` — détection
  probabiliste (capteurs, résolution, brouilleurs, furtivité, contact visuel
  < 80 u), déplacement, tirs avec trajectoires, dégâts par composant, réaction
  au tir (estimation de l'origine, section 9 du cahier des charges).
- **Loin du joueur** : déplacements pas à pas (`FAR_MOVE_INTERVAL`), rencontres
  par district (`FAR_ENCOUNTER_INTERVAL`) résolues par `abstract_battle` :
  probabilité logistique fondée sur la puissance réelle (armes, blindage,
  vitesse, détection), dégâts distribués sur les composants, résultat
  **enregistré dans `world.battle_log` et jamais re-tiré**.
- Le passage détaillé ↔ abstrait ne réinitialise rien : PV, positions,
  détections (persistées dans `world.runtime`) et résultats passés sont conservés.

## Détection (pas de révélation automatique)

Un ennemi n'est visible que si : contact visuel (< 80 unités), OU
`distée ≤ portée_capteur × signature_cible` ET tir de détection réussi
`p = (0.25 + 0.55 × résolution) × signature × (1 − 0.5 × brouillage)`.
Une caméra longue portée de faible résolution détecte loin mais imprécisément
(chaque méca détecté est mémorisé par id ; la finesse d'identification reste à
affiner côté client selon la résolution).

## Épaves et récupération

- TTL strict : `expires_at = destruction + 60 s` (config `WRECK_TTL`).
- L'épave sérialise l'état exact des pièces au moment de la destruction.
- `salvage_wreck(..., enemies_nearby=True)` **refuse** (événement
  `salvage_refused/combat_prioritaire`) : le combat prime toujours.
- Capacité de transport (`cargo`) limite le prélèvement ; les pièces détruites
  ne sont pas récupérables.

## Gangs

- 9 traits combinables (`TRAITS`) modulant seuil/probabilité d'attaque,
  garnison, remises de réparation, commerce, biais de récupération.
- Cycle de décision (`gang_tick`, toutes les 60 s) : revenus du territoire →
  réparations → récupération d'épaves → construction depuis plans validés
  (achat des pièces au prix du marché) → expansion militaire (combat abstrait,
  annexion des quartiers neutres) → vente du surplus (trait `trader`).
- Mémoire d'hostilité (`gang.memory`) : un gang attaqué plusieurs fois
  priorise son agresseur ; historique de décisions conservé.
- **Bot Workshop** : un plan doit être `validated` ET (`tested` OU
  `allow_untested_blueprints`) pour être affecté à un gang.

## Économie

- Marché : prix = prix de base × indice de catégorie ; chaque transaction
  déplace l'indice (`MARKET_DRIFT`), décroissance naturelle vers 1.0.
- Enchères : séquestre des pièces (ou du méca) au dépôt — aucune duplication
  possible ; enchérisseur précédent remboursé ; vendeur payé (commission 5 %) ;
  `public_view()` anonyme, identités conservées dans le journal interne.

## Persistance

- Chaque entité implémente `to_dict()/from_dict()` ; `World.to_dict()` couvre
  l'intégralité de l'état (quartiers, gangs, mécas, pièces, épaves, enchères,
  journal, runtime de combat).
- Écriture atomique : fichier temporaire + `os.replace` → aucune sauvegarde à
  moitié écrite ne peut être chargée.
- Reprise : `load_from_file` reconstruit un `World` identique (testé par
  comparaison d'empreinte d'état) et la simulation repart exactement où elle
  s'était arrêtée.
- **PostgreSQL (à venir)** : la couche `persistence.py` est le point de branchement ;
  les mêmes `to_dict()/from_dict()` alimenteront des tables par entité
  (districts, mechas, parts, gangs, auctions, events) avec transactions.

## Déterminisme et reproductibilité

- La carte est entièrement fonction de la seed (Voronoi + tirages `random.Random(f"map:{seed}")`).
- Le moteur dérive chaque tirage de `(seed, tick, purpose)` — pas d'état RNG à
  sauvegarder, reprise déterministe.

## Optimisation (serveur 4 Go)

- Simulation par événements et intervalles : IA des gangs 1/60 s, rencontres
  abstraites 1/120 s, déplacements lointains 1/30 s, marché 1/60 s.
- Seules les entités proches du focus subissent la simulation détaillée.
- Journal d'événements borné (500 entrées, séquence monotone).
- Snapshots atomiques à la demande (endpoint `/admin/world/save`) ; un
  scheduler périodique peut être ajouté sans toucher au moteur.

## Limites connues (assumées, phase moteur)

- Les missiles n'ont pas encore de trajectoire guidée pas-à-pas en combat
  détaillé (traités comme tirs à probabilité) — prévu en phase D+.
- Le passage détaillé du déplacement en zone focus utilise le pas simple du
  combat ; la navigation par routes n'est pas encore branchée sur le LOD détaillé.
- L'éditeur administrateur graphique (carte interactive) appartient à la phase G
  (interfaces) ; les endpoints d'administration existent déjà.
- Pas de chiffrement/authentification encore : à ajouter avec le client.
