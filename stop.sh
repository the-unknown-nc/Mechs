#!/usr/bin/env bash
# Arrête le serveur Mechs Sandbox lancé en arrière-plan (si PID file présent).
set -euo pipefail
cd "$(dirname "$0")"

if [ -f .server.pid ]; then
    PID=$(cat .server.pid)
    if kill "$PID" 2>/dev/null; then
        echo "[mechs] Serveur $PID arrêté."
    else
        echo "[mechs] Processus $PID introuvable (déjà arrêté ?)."
    fi
    rm -f .server.pid
else
    echo "[mechs] Aucun PID enregistré. Si le serveur tourne au premier plan, arrête-le avec Ctrl+C."
    pkill -f "python -m mechs.server" 2>/dev/null && echo "[mechs] Serveur arrêté." || echo "[mechs] Aucun serveur en cours."
fi
