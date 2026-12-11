# Installation du serveur — Debian 12 (sans interface graphique)

## 0. Lancement local sur votre ordinateur (Kali / Debian)

Pour faire tourner le serveur chez vous, une seule commande suffit :

```bash
./start.sh
```

- Premier lancement : création du venv et installation des dépendances
  automatiques (si `python3-venv` manque : `sudo apt install -y python3-venv`).
- Serveur disponible sur <http://127.0.0.1:8000> (test interactif :
  <http://127.0.0.1:8000/docs>).
- Base SQLite locale `./data/mechs.db` : rien à installer.
- Configuration optionnelle : copier `.env.example` vers `.env`.
- Arrêt : `Ctrl+C`, ou `./stop.sh` si lancé en arrière-plan.
- Suivre les journaux : `tail -f logs/mechs.log`.

Le reste de ce document concerne le déploiement du serveur dédié Debian 12.

## 1. Prérequis système

```bash
sudo apt update
sudo apt install -y python3 python3-venv python3-pip postgresql git
```

## 2. Base de données PostgreSQL

```bash
sudo -u postgres psql <<'SQL'
CREATE USER mechs WITH PASSWORD 'CHANGEZ_MOI';
CREATE DATABASE mechs OWNER mechs;
SQL
```

## 3. Application

```bash
sudo useradd -m -s /bin/bash mechs
sudo -iu mechs
git clone <URL_DU_DEPOT> ~/mechs-sandbox && cd ~/mechs-sandbox
python3 -m venv .venv && source .venv/bin/activate
pip install -e .
```

## 4. Configuration

Créer `~/mechs-sandbox/.env` :

```env
MECHS_DATABASE_URL=postgresql+asyncpg://mechs:CHANGEZ_MOI@localhost:5432/mechs
MECHS_DATA_DIR=/home/mechs/mechs-sandbox/data
MECHS_BACKUP_DIR=/home/mechs/mechs-sandbox/backups
MECHS_LOG_DIR=/home/mechs/mechs-sandbox/logs
MECHS_LOG_LEVEL=INFO
MECHS_WORLD_SEED=votre-seed-de-monde
MECHS_MAX_CACHED_CHUNKS=256
MECHS_AUTOSAVE_SECONDS=30
MECHS_API_HOST=0.0.0.0
MECHS_API_PORT=8000
```

> Ne jamais committer ce fichier : il contient le mot de passe de la base.

## 5. Schéma de base

```bash
python -m mechs.scripts.init_db
```

## 6. Service systemd

`/etc/systemd/system/mechs.service` :

```ini
[Unit]
Description=Mechs Sandbox — moteur serveur
After=network.target postgresql.service

[Service]
User=mechs
WorkingDirectory=/home/mechs/mechs-sandbox
ExecStart=/home/mechs/mechs-sandbox/.venv/bin/python -m mechs.server
Restart=always
RestartSec=5
MemoryMax=3G

[Install]
WantedBy=multi-user.target
```

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now mechs
sudo systemctl status mechs
journalctl -u mechs -f        # journaux live
```

## 7. Vérification

```bash
curl http://localhost:8000/health
# {"status":"ok","version":"0.1.0"}
```

## 8. Sauvegardes

- **Snapshots applicatifs** : `POST /worlds/{id}/snapshots` (fichiers JSON dans
  `MECHS_BACKUP_DIR`), restauration par `POST .../snapshots/{sid}/restore`.
- **Sauvegarde système** recommandée (cron) :

```bash
#!/bin/bash
# /etc/cron.daily/mechs-backup
sudo -u postgres pg_dump mechs | gzip > /var/backups/mechs/db-$(date +%F).sql.gz
tar czf /var/backups/mechs/files-$(date +%F).tar.gz /home/mechs/mechs-sandbox/backups
```

## 9. Surveillance

- `GET /worlds/{id}/stats` : chunks en cache, chunks sales, mémoire estimée.
- Journaux : `logs/mechs.log` (rotation 2 Mo × 3) et `journalctl -u mechs`.
- `MemoryMax=3G` dans l'unité systemd protège le serveur (4 Go au total).

## 10. Connection du futur client 2D

Le client se connectera en HTTP à `http://<serveur>:8000` et en WebSocket à
`ws://<serveur>:8000/ws/{world_id}` (socle déjà en place). Le client n'est pas
développé : son démarrage attend votre autorisation explicite.
