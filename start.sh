#!/usr/bin/env bash
# Lancement local du serveur Mechs Sandbox (Kali / Debian).
# Premier lancement : installe l'environnement et les dépendances.
# Ensuite : démarre directement le serveur sur http://127.0.0.1:8000
set -euo pipefail
cd "$(dirname "$0")"

PYTHON=python3

if ! command -v "$PYTHON" >/dev/null 2>&1; then
    echo "[mechs] Python 3 est requis : sudo apt install -y python3 python3-venv python3-pip" >&2
    exit 1
fi

if [ ! -d .venv ]; then
    echo "[mechs] Premier lancement : creation de l'environnement virtuel..."
    if ! $PYTHON -m venv .venv 2>/dev/null; then
        echo "[mechs] Module venv absent. Installe-le avec :" >&2
        echo "[mechs]   sudo apt install -y python3-venv" >&2
        exit 1
    fi
fi

# shellcheck disable=SC1091
source .venv/bin/activate

if ! python -c "import fastapi, sqlalchemy, uvicorn" >/dev/null 2>&1; then
    echo "[mechs] Installation des dependances (une seule fois)..."
    pip install --quiet -e .
fi

mkdir -p data backups logs

echo "[mechs] Serveur local : http://127.0.0.1:8000  (interface de test : http://127.0.0.1:8000/docs)"
echo "[mechs] Arret : Ctrl+C"
exec python -m mechs.server
