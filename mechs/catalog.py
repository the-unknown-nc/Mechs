"""Catalogue de composants, extensible sans refonte du système.

Chaque composant possède : nom, identifiant unique, taille sur la grille,
prix, poids, résistance, qualité, consommation éventuelle et caractéristiques
techniques. Ajouter un composant = appeler `register()` ; rien d'autre à modifier.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace

CONDITIONS = ("intact", "light", "damaged", "heavy", "destroyed")
EFFICIENCY = {"intact": 1.0, "light": 0.75, "damaged": 0.5, "heavy": 0.25, "destroyed": 0.0}

CATEGORIES = (
    "structure", "armor", "engine", "movement", "weapon",
    "sensor", "energy", "comms", "special",
)


def condition_for(hp_fraction: float) -> str:
    """État d'un composant déduit de sa fraction de points de vie."""
    if hp_fraction <= 0.0:
        return "destroyed"
    if hp_fraction >= 0.85:
        return "intact"
    if hp_fraction >= 0.60:
        return "light"
    if hp_fraction >= 0.35:
        return "damaged"
    return "heavy"


@dataclass(frozen=True)
class ComponentDef:
    id: str
    name: str
    category: str
    w: int = 1
    h: int = 1
    price: float = 0.0
    weight: float = 1.0
    hp: float = 50.0
    quality: int = 2          # 1 (médiocre) à 5 (excellent)
    power_draw: float = 0.0
    power_output: float = 0.0
    stats: dict = field(default_factory=dict)


_CATALOG: dict[str, ComponentDef] = {}


class CatalogError(ValueError):
    pass


def register(defn: ComponentDef) -> None:
    if defn.category not in CATEGORIES:
        raise CatalogError(f"catégorie inconnue : {defn.category}")
    if defn.w < 1 or defn.h < 1:
        raise CatalogError(f"taille invalide pour {defn.id}")
    _CATALOG[defn.id] = defn


def get(def_id: str) -> ComponentDef:
    try:
        return _CATALOG[def_id]
    except KeyError:
        raise CatalogError(f"composant inconnu : {def_id}") from None


def exists(def_id: str) -> bool:
    return def_id in _CATALOG


def all_defs() -> list[ComponentDef]:
    return sorted(_CATALOG.values(), key=lambda d: d.id)


def reset_catalog() -> None:
    _CATALOG.clear()


def update(def_id: str, **changes) -> ComponentDef:
    d = get(def_id)
    new = replace(d, **changes)
    _CATALOG[def_id] = new
    return new


def load_initial_catalog() -> None:
    """Catalogue initial cohérent, volontairement restreint et extensible."""

    def r(id, name, category, **kw):
        register(ComponentDef(id=id, name=name, category=category, **kw))

    # Structure / blindage
    r("structure_block", "Bloc structurel", "structure", hp=90, weight=1.0, price=40, quality=2)
    r("armor_plate", "Plaque de blindage", "armor", hp=170, weight=3.0, price=130, quality=2)
    r("composite_armor", "Blindage composite", "armor", hp=260, weight=4.0, price=260, quality=4)

    # Énergie
    r("battery", "Batterie", "energy", hp=40, weight=1.0, price=80, power_output=40, quality=2)
    r("fuel_cell", "Pile à combustible", "energy", hp=60, weight=3.0, price=350, power_output=120, power_draw=0, quality=3)
    r("reactor", "Réacteur compact", "energy", hp=120, weight=6.0, price=1000, w=2, h=1, power_output=240, quality=4)

    # Moteur / déplacement
    r("engine_mk1", "Moteur standard", "engine", hp=80, weight=4.0, price=300, power_draw=10, quality=2)
    r("engine_mk2", "Moteur renforcé", "engine", hp=100, weight=5.0, price=600, power_draw=14, quality=4)
    r("wheels", "Roues", "movement", hp=60, weight=2.0, price=100, stats={"speed": 34}, quality=2)
    r("tracks", "Chenilles", "movement", hp=110, weight=3.0, price=180, stats={"speed": 24}, quality=3)
    r("legs", "Jambes mécaniques", "movement", hp=90, weight=3.0, price=260, stats={"speed": 28}, quality=3)

    # Armes
    r("machinegun", "Mitrailleuse lourde", "weapon", hp=50, weight=1.0, price=250,
      power_draw=4, stats={"range": 100, "accuracy": 0.80, "damage": 10, "rate": 4.0}, quality=2)
    r("autocannon", "Canon automatique", "weapon", hp=60, weight=2.0, price=400,
      power_draw=8, stats={"range": 180, "accuracy": 0.75, "damage": 22, "rate": 1.2}, quality=2)
    r("heavy_cannon", "Canon lourd", "weapon", hp=80, weight=4.0, price=800,
      power_draw=14, stats={"range": 320, "accuracy": 0.65, "damage": 55, "rate": 0.4}, quality=3)
    r("sniper_cannon", "Canon longue portée", "weapon", hp=70, weight=4.0, price=1000,
      power_draw=16, stats={"range": 480, "accuracy": 0.55, "damage": 70, "rate": 0.25}, quality=3)
    r("artillery", "Pièce d'artillerie", "weapon", hp=90, weight=5.0, price=1400, w=2, h=1,
      power_draw=20, stats={"range": 600, "accuracy": 0.45, "damage": 90, "rate": 0.12}, quality=4)
    r("missile_launcher", "Lance-missiles", "weapon", hp=60, weight=3.0, price=900,
      power_draw=10, stats={"range": 500, "accuracy": 0.80, "damage": 45, "rate": 0.3, "guided": True}, quality=3)
    r("guided_missile_pod", "Batterie de missiles guidés", "weapon", hp=60, weight=3.0, price=1300,
      power_draw=12, stats={"range": 650, "accuracy": 0.90, "damage": 60, "rate": 0.2, "guided": True}, quality=4)
    r("aa_gun", "Canon anti-missiles", "weapon", hp=50, weight=1.5, price=500,
      power_draw=6, stats={"range": 250, "accuracy": 0.85, "damage": 12, "rate": 3.0, "antimissile": True}, quality=3)

    # Capteurs
    r("radar_mk1", "Radar Mk1", "sensor", hp=40, weight=1.0, price=250, power_draw=4,
      stats={"range": 350, "resolution": 0.4}, quality=2)
    r("radar_mk2", "Radar Mk2", "sensor", hp=50, weight=1.5, price=550, power_draw=6,
      stats={"range": 500, "resolution": 0.6}, quality=3)
    r("camera_lr", "Caméra longue portée", "sensor", hp=30, weight=0.5, price=300, power_draw=2,
      stats={"range": 550, "resolution": 0.25}, quality=2)
    r("thermal_sensor", "Détecteur thermique", "sensor", hp=30, weight=0.5, price=380, power_draw=3,
      stats={"range": 260, "resolution": 0.8}, quality=3)
    r("proximity_sensor", "Capteur de proximité", "sensor", hp=30, weight=0.5, price=150, power_draw=1,
      stats={"range": 80, "resolution": 0.9}, quality=2)
    r("targeting_computer", "Calculateur de ciblage", "sensor", hp=50, weight=1.0, price=600, power_draw=5,
      stats={"accuracy_bonus": 0.10}, quality=3)

    # Communications / guerre électronique
    r("comms_antenna", "Antenne de communication", "comms", hp=30, weight=0.5, price=150, power_draw=2,
      stats={"comm_range": 900}, quality=2)
    r("longwave_antenna", "Antenne grandes ondes", "comms", hp=40, weight=1.0, price=400, power_draw=3,
      stats={"comm_range": 1600}, quality=3)
    r("jammer", "Brouilleur", "comms", hp=40, weight=1.0, price=450, power_draw=8,
      stats={"jamming": 0.4, "range": 300}, quality=3)
    r("stealth_module", "Module furtif", "special", hp=40, weight=1.0, price=700, power_draw=10,
      stats={"signature": 0.5}, quality=4)

    # Équipements spéciaux
    r("cargo_module", "Module de chargement", "special", hp=60, weight=2.0, price=200,
      stats={"cargo": 250}, quality=2)
    r("salvage_claw", "Pince de récupération", "special", hp=70, weight=2.0, price=260,
      stats={"cargo": 120}, quality=2)
    r("repair_kit", "Kit de réparation de campagne", "special", hp=40, weight=1.0, price=350, power_draw=5,
      stats={"repair_rate": 20}, quality=3)


load_initial_catalog()
