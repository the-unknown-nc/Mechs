"""Configuration, erreurs et garanties du cahier des charges."""

from __future__ import annotations

from mechs.config import Settings
from mechs.errors import ConflictError, NotFoundError, ValidationError


def test_settings_env_prefix():
    settings = Settings(
        database_url="sqlite+aiosqlite:///:memory:",
        gravity=1.5,
        _env_file=None,
    )
    assert settings.gravity == 1.5
    assert settings.chunk_size == 64
    assert settings.world_size_tiles == settings.world_size_chunks * settings.chunk_size


def test_error_payload_shape():
    err = NotFoundError("objet absent", details={"id": "x"})
    payload = err.to_payload()
    assert payload["error"]["code"] == "not_found"
    assert payload["error"]["details"] == {"id": "x"}
    assert err.status_code == 404

    assert ValidationError("v").status_code == 422
    assert ConflictError("c").status_code == 409


def test_settings_defaults_have_no_economy():
    settings = Settings(_env_file=None)
    public = set(Settings.model_fields)
    forbidden = {"currency", "price", "market", "auction", "bot", "faction"}
    assert not (public & forbidden), "Aucun paramètre économique ou de bot n'est autorisé"
