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
| `mechs/missions.py` | Missions joueur (chasse, récupération, exploration), réputation |
| `mechs/poi.py` | Points de récupération : exploitation, épuisement, reconstitution |
| `mechs/admin.py` | Phase G : regénération sélective, duplication, reset, simulation de test, prévisualisation |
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

## Missiles guidés et interception

Les armes `guided` ne font pas de dégâts instantanés : elles spawnent un
projectile (`world.runtime["_projectiles"]`, persisté) qui vole pas à pas
(`MISSILE_SPEED`, guidage continu vers la cible) et frappe un composant à
l'impact. Les armes `antimissile` (canons AA) tirent chaque tick sur les
projectiles ennemis à portée avec une probabilité
`précision × MISSILE_INTERCEPT_FACTOR`. Un missile dont la cible disparaît se
dissipe (pas de missile fantôme). Les kills sont attribués (`killer`) :
le joueur perd en réputation auprès du gang victime et ses missions de chasse
progressent.

## Missions joueur

- Génération periodique dans les quartiers à POI (max 5 ouvertes) :
  `hunt` (détruire un méca d'un gang ciblé), `salvage` (récupérer une épave
  dans le quartier), `explore` (visiter le quartier).
- Acceptation via API ; complétion par les événements réels du monde
  (`notify_kill`, `notify_salvage`, `notify_explore`) ; récompense créditée.
- La réputation joueur (`world.player_reputation`) descend quand le joueur
  détruit des mécas d'un gang ; en dessous de −2, ce gang le considère hostile.

## Administration du monde (phase G)

- **Regénération sélective** (`admin.regenerate`) : `terrain`, `resources`,
  `pois`, `districts` (carte complète, gangs replacés), `gangs`, `territories`,
  `bases` — chaque aspect est seedé indépendamment.
- **Config validée / reset** : `commit_config` gèle un snapshot
  (`world.initial_config`, persisté) ; `reset_world` restaure exactement cette
  configuration sans supprimer les fichiers, et reste répétable.
- **Duplication** : `duplicate(world, id)` produit une copie indépendante
  (utilisée pour la simulation de test et le multi-mondes côté serveur).
- **Simulation de test** : `test_simulation` fait vivre une copie N jours
  (dt accéléré) et renvoie un rapport (batailles, conquêtes, budgets, événements)
  sans toucher au vrai monde.
- **Prévisualisation** : `preview` renvoie quartiers, propriétaires, couleurs,
  gangs, routes et zones disputées — prêt pour un rendu côté client.

## Persistance

- Chaque entité implémente `to_dict()/from_dict()` ; `World.to_dict()` couvre
  l'intégralité de l'état (quartiers, gangs, mécas, pièces, épaves, enchères,
  journal, runtime de combat).
- Écriture atomique : fichier temporaire + `os.replace` → aucune sauvegarde à
  moitié écrite ne peut être chargée.
- Reprise : `load_from_file` reconstruit un `World` identique (testé par
  comparaison d'empreinte d'état) et la simulation repart exactement où elle
  s'était arrêtée.
- **Pas de PostgreSQL, assumé** : l'état complet tient en quelques Mo de JSON
  (mesuré : 34 Mo RSS avec 200 mécas / 10 gangs / 60 quartiers). Les snapshots
  atomiques couvrent le besoin ; une base ajouterait de la RAM consommée en
  continu sur un serveur à 4 Go pour aucun bénéfice à cette échelle.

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

## Renforts (spec §9)

À chaque décision de gang, les quartiers menacés (ennemis hostiles présents)
déclenchent un appel de renforts : jusqu'à `REINFORCE_MAX_DEFAULT` mécas (3 pour
un gang `defensive`) quittent les secteurs calmes et rejoignent le quartier
menacé. Événement `reinforcements_sent` journalisé ; un gang défensif garde
toujours une garnison à la base.

## Points de récupération (spec §14)

- Chaque POI possède un stock réel `{scrap, components}` et une capacité
  d'origine (mémorisée au premier contact, persistée).
- **Exploitation** (`poi.harvest`) : prélèvement limité par cycle — la
  ferraille est convertie en crédits, les composants deviennent de vraies
  pièces dans l'inventaire du propriétaire (gang via `gang_tick`, joueur via
  `POST /poi/harvest` avec un méca sur place).
- **Épuisement** : stock vide → `depleted = true`.
- **Reconstitution** : tous les `POI_REGEN_INTERVAL` ticks, les stocks
  remontent vers leur capacité (`poi.regen_tick`) et le POI se réactive.
- Les cibles d'expansion des gangs sont priorisées par richesse en POI
  (`loot_value`) : conquérir un quartier sert à quelque chose.

## Authentification

Si `MECHS_ADMIN_TOKEN` est défini, toute route d'administration ou d'écriture
exige l'en-tête `X-Admin-Token` (comparaison à temps constant). Les lectures
d'état (`/world/state`, `/world/map`, `GET /missions`, `/ws`) restent ouvertes
pour le client. Sans variable définie (dev), l'API est ouverte.

## Test de charge

`benchmarks/load_test.py` — 60 quartiers, 10 gangs, 200 mécas, 7 200 ticks
(2 h de temps monde) :

```
simulation      : 2.95 s (2438 ticks/s, 0.4 ms/tick)
mémoire max RSS : 34 Mo
batailles       : 29 ; mécas détruits : 489
```

Marge confortable pour un serveur 4 Go : le LOD abstrait et les intervalles
d'événements tiennent largement la charge à cette échelle.

## Limites connues (assumées, phase moteur)

- Le passage détaillé du déplacement en zone focus utilise le pas simple du
  combat ; la navigation par routes n'est pas encore branchée sur le LOD détaillé.
- Les missions sont à cible unique (`required = 1`) ; les chaînes de missions
  et les missions de gangs restent à ajouter.
- Pas de chiffrement/authentification encore : à ajouter avec le client.
