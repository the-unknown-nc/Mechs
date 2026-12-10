# Feuille de route

## Règles permanentes

Aucun bot · aucune IA autonome · aucune faction · aucun marché · aucun argent ·
aucun prix · aucun achat/vente · aucune réintroduction de ces systèmes sous un
autre nom. Les composants sont obtenus par récupération, fabrication et
fonctions du sandbox — jamais par un marché.

## Phase A — Architecture ✅ (terminée, testée)

- [x] Structure modulaire du backend.
- [x] Base de données asynchrone (PostgreSQL prod / SQLite dev).
- [x] API HTTP + WebSocket de base.
- [x] Monde à seed reproductible, terrain procédural par chunks.
- [x] Quartiers en polygones irréguliers (BSP déterministe).
- [x] Cache LRU, flush, autosave périodique.
- [x] Snapshots complets + restauration.
- [x] Journalisation rotative, erreurs normalisées, 26 tests.

## Phase B — Monde ouvert 🔜

- [ ] Génération séparée : routes, bâtiments, usines, entrepôts, garages,
      hangars, points de récupération, ressources (clés de seed indépendantes).
- [ ] Routes et autoroutes reliant les quartiers ; ponts.
- [ ] Bâtiments persistants et modifiables/déstructurables.
- [ ] Zones désertiques, plaines, montagnes, bases abandonnées.
- [ ] Écriture des modifications de la carte en base.

## Phase C — Construction des méchas 🔜

- [ ] Grille d'atelier, placement/rotation/copie/sélection multiple.
- [ ] Catalogue extensible (structure, blindage, moteurs, roues, chenilles,
      propulsion, transmissions, batteries, générateurs, câblage, canons,
      tourelles, lance-missiles, radars, caméras, capteurs, antennes,
      refroidissement, équipements spéciaux) — sans aucun prix.
- [ ] Connexions (énergie, transmissions) et vérification automatique
      (étape 7 du cahier des charges).
- [ ] Versions et sauvegarde des plans.

## Phase D — Physique 🔜

- [ ] Poids, centre de gravité, répartition, puissance/position des moteurs.
- [ ] Vitesse, accélération, freinage, rotation, stabilité.
- [ ] Collisions chunk/objet, contraintes mécaniques.

## Phase E — Destruction et réparation 🔜

- [ ] État individuel par composant (intact → détruit).
- [ ] Réparation, retrait, réemploi, recyclage.
- [ ] Épaves persistantes fidèles au contenu au moment de la destruction.

## Phase F — Armes et équipements 🔜

- [ ] Projectiles simulés (trajectoire, collision, impact, explosion).
- [ ] Caractéristiques d'armes complètes (portée, précision, cadence,
      rechargement, énergie, orientation, état).
- [ ] Radars/caméras/capteurs avec portée distincte et occlusion.
- [ ] Cibles inertes (aucune IA) sur terrains de test.

## Phase G — Sandbox et administration 🔜

- [ ] Éditeur administrateur du monde (carte, quartiers, routes, bâtiments).
- [ ] Gestion du joueur, zones de construction/test, restauration.
- [ ] Paramètres sandbox persistés (gravité, dégâts, matériaux, ressources).

## Phase H — Tests et stabilisation 🔜

- [ ] Scénarios de bout en bout (génération → construction → déplacement →
      combat → destruction → réparation → sauvegarde → redémarrage).
- [ ] Benchmarks mémoire/CPU sur serveur 4 Go.

## Après validation explicite uniquement

- Client graphique 2D (sprites originaux, caméra libre, zoom par chunks,
  éditeur de construction). **Rien ne commence sans accord.**
