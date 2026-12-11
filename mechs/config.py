"""Configuration centralisée du serveur.

Toutes les valeurs sont surchargées par des variables d'environnement avec le
préfixe ``MECHS_`` (ex. ``MECHS_DATABASE_URL``) ou par un fichier ``.env``.
"""

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="MECHS_", env_file=".env", extra="ignore")

    # Base de données (PostgreSQL en production, SQLite pour le développement/tests)
    database_url: str = "sqlite+aiosqlite:///./data/mechs.db"

    # Répetoires d'exécution
    data_dir: str = "./data"
    backup_dir: str = "./backups"
    log_dir: str = "./logs"
    log_level: str = "INFO"

    # Monde
    world_seed: str = "mechs-default-seed"
    world_size_chunks: int = 256
    chunk_size: int = 64

    # Optimisation mémoire (serveur 4 Go de RAM)
    max_cached_chunks: int = 256

    # Sauvegardes périodiques
    autosave_seconds: int = 30

    # Paramètres sandbox administrateur (valeurs par défaut du simulateur)
    gravity: float = 9.81
    damage_multiplier: float = 1.0
    material_resistance_multiplier: float = 1.0
    resource_abundance: float = 1.0

    # API (127.0.0.1 = accès local uniquement ; 0.0.0.0 sur le serveur dédié)
    api_host: str = "127.0.0.1"
    api_port: int = 8000

    @property
    def world_size_tiles(self) -> int:
        return self.world_size_chunks * self.chunk_size


@lru_cache
def get_settings() -> Settings:
    return Settings()
