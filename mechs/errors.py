"""Hiérarchie d'erreurs du moteur et gestionnaires d'erreurs FastAPI.

Toutes les erreurs renvoyées par l'API utilisent une enveloppe commune :
``{"error": {"code": ..., "message": ..., "details": ...}}``.
"""

from __future__ import annotations

import logging

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

logger = logging.getLogger(__name__)


class MechsError(Exception):
    """Erreur de base du moteur."""

    code = "internal_error"
    status_code = 500

    def __init__(self, message: str, *, details: dict | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.details = details or {}

    def to_payload(self) -> dict:
        return {"error": {"code": self.code, "message": self.message, "details": self.details}}


class NotFoundError(MechsError):
    code = "not_found"
    status_code = 404


class ValidationError(MechsError):
    code = "validation_error"
    status_code = 422


class ConflictError(MechsError):
    code = "conflict"
    status_code = 409


class StorageError(MechsError):
    code = "storage_error"
    status_code = 500


def register_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(MechsError)
    async def _mechs_error(_: Request, exc: MechsError) -> JSONResponse:
        if exc.status_code >= 500:
            logger.exception("Erreur moteur: %s", exc.message)
        return JSONResponse(status_code=exc.status_code, content=exc.to_payload())

    @app.exception_handler(Exception)
    async def _unhandled(_: Request, exc: Exception) -> JSONResponse:
        logger.exception("Erreur inattendue: %s", exc)
        err = MechsError("Erreur interne du serveur")
        return JSONResponse(status_code=500, content=err.to_payload())
