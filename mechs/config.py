"""Constantes de configuration du moteur.

Toutes les valeurs critiques du moteur sont centralisées ici afin de rester
paramétrables sans toucher à la logique.
"""

# Épaves
WRECK_TTL = 60.0  # secondes de simulation avant disparition définitive

# Simulation
DETAILED_RADIUS = 800.0     # rayon (unités monde) de simulation détaillée autour du joueur
FAR_MOVE_INTERVAL = 30      # ticks entre deux pas de déplacement lointain
FAR_ENCOUNTER_INTERVAL = 120  # ticks entre deux vérifications de rencontres abstraites
GANG_AI_INTERVAL = 60       # ticks entre deux décisions de gang
MARKET_DRIFT_INTERVAL = 60  # ticks entre deux évolutions du marché

# Grille de construction par défaut
GRID_W = 12
GRID_H = 12

# Combat
DESTROYED_HP_FRACTION = 0.15  # fraction de PV totale sous laquelle un méca est détruit
DETAILED_MAX_TICKS = 600      # durée max d'une bataille détaillée (ticks de 1 s)

# Économie
AUCTION_FEE = 0.05       # commission prélevée au vendeur
MARKET_INDEX_MAX = 2.0
MARKET_INDEX_MIN = 0.5
MARKET_DRIFT = 0.01      # évolution par transaction
MARKET_DECAY = 0.02      # retour vers l'indice 1.0 par tick marché

# Joueurs / gangs
PLAYER_ID = "player"
PLAYER_START_BUDGET = 5000.0
GANG_BASE_INCOME = 50.0
GANG_SCRAP_INCOME = 2.0  # crédits par unité de ferraille par tick gang
REPAIR_COST_PER_HP = 0.5

# Événements
MAX_EVENTS = 500

# Missiles guidés (trajectoire pas-à-pas en combat détaillé)
MISSILE_SPEED = 160.0
MISSILE_INTERCEPT_FACTOR = 0.5  # chance d'interception par tick pour un canon AA

# Missions
MISSION_MAX_OPEN = 5
MISSION_BASE_REWARD = 200.0
MISSION_DANGER_REWARD = 600.0
MISSION_HUNT_BONUS = 300.0

# Points de récupération (POI)
POI_REGEN_INTERVAL = 600   # ticks entre deux reconstitutions des stocks
POI_REGEN_SCRAP = 3        # ferraille reconstituée par cycle
POI_REGEN_COMPONENTS = 1   # composants reconstitués par cycle
POI_HARVEST_SCRAP = 10     # ferraille max prélevée par exploitation
POI_HARVEST_COMPONENTS = 1 # composants max prélevés par exploitation
SCRAP_CREDIT_VALUE = 3.0   # crédits par unité de ferraille

# Renforts
REINFORCE_MAX_DEFAULT = 2  # mécas envoyés par décision de renfort
REINFORCE_MAX_DEFENSIVE = 3
