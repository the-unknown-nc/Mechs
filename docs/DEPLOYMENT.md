# Déploiement du serveur (Debian 12) et lancement du client

## 1. Installer le serveur

### Option A — cloner directement depuis GitHub (recommandé)

```bash
ssh user@IP_SERVEUR
sudo apt update && sudo apt install -y python3 python3-venv python3-pip git
git clone https://github.com/the-unknown-nc/Mechs
cd Mechs
python3 -m venv .venv
.venv/bin/pip install -e .
```

### Option B — envoyer les fichiers depuis ton PC avec scp

```bash
# sur ton PC : récupérer le dépôt
git clone https://github.com/the-unknown-nc/Mechs
cd Mechs

# transférer (rsync garde les droits et permet de re-synchroniser vite ;
# scp fonctionne aussi mais renvoie tout à chaque fois)
rsync -av --exclude '.git' --exclude '.venv' --exclude '__pycache__' \
     ./ user@IP_SERVEUR:~/Mechs/
# équivalent scp :
# scp -r ./ user@IP_SERVEUR:~/Mechs/
```

Puis sur le serveur : `cd ~/Mechs` et reprendre la création du venv ci-dessus.

> Pour les mises à jour ultérieures, l'option A est plus simple : `git pull`
> sur le serveur suffit, au lieu de re-transférer tous les fichiers.

## 2. Configurer et lancer

Crée un token admin (n'importe quelle longue chaîne aléatoire) :

```bash
openssl rand -hex 32   # note le résultat : c'est ton MECHS_ADMIN_TOKEN
```

Lancement manuel (test) :

```bash
MECHS_AUTOTICK=1 MECHS_ADMIN_TOKEN="ton-token" \
  MECHS_SAVE_PATH=$HOME/Mechs/data/world.json \
  .venv/bin/uvicorn mechs.server:app --host 0.0.0.0 --port 8000
```

- `MECHS_AUTOTICK=1` : le monde vit en continu, même sans client connecté.
- `MECHS_ADMIN_TOKEN` : protège toutes les écritures/admin (obligatoire avant
  d'ouvrir le port). Le client devra fournir ce même token.
- `MECHS_SAVE_PATH` : chemin du snapshot (`POST /admin/world/save`).

### Service systemd (démarrage auto, survit aux déconnexions)

```bash
sudo tee /etc/systemd/system/mechs.service > /dev/null <<'EOF'
[Unit]
Description=Mechs — serveur de simulation
After=network.target

[Service]
User=VOTRE_USER
WorkingDirectory=/home/VOTRE_USER/Mechs
Environment=MECHS_AUTOTICK=1
Environment=MECHS_ADMIN_TOKEN=VOTRE_TOKEN
Environment=MECHS_SAVE_PATH=/home/VOTRE_USER/Mechs/data/world.json
ExecStart=/home/VOTRE_USER/Mechs/.venv/bin/uvicorn mechs.server:app --host 0.0.0.0 --port 8000
Restart=always
RestartSec=3

[Install]
WantedBy=multi-user.target
EOF

sudo systemctl daemon-reload
sudo systemctl enable --now mechs
journalctl -u mechs -f        # voir les logs
```

> ⚠️ Pas de sauvegarde périodique automatique (ton choix) : pense à sauvegarder
> manuellement après une session de jeu importante :
> `curl -X POST localhost:8000/admin/world/save -H 'X-Admin-Token: ton-token' \
>  -H 'Content-Type: application/json' -d '{}'`

### Ouvrir le port

```bash
sudo apt install -y ufw
sudo ufw allow 8000/tcp
sudo ufw enable
```

## 3. Créer le monde (une fois)

```bash
curl -X POST localhost:8000/admin/world -H 'X-Admin-Token: ton-token' \
     -H 'Content-Type: application/json' -d '{"seed": 42, "n_districts": 24}'

# gangs de départ
curl -X POST localhost:8000/admin/gangs -H 'X-Admin-Token: ton-token' \
     -H 'Content-Type: application/json' \
     -d '{"name": "Forgerons", "traits": ["aggressive", "organised"], "budget": 20000}'
curl -X POST localhost:8000/admin/gangs -H 'X-Admin-Token: ton-token' \
     -H 'Content-Type: application/json' \
     -d '{"name": "Vautours", "traits": ["scavenger", "opportunist"], "budget": 15000}'

# valider la configuration (point de retour du reset)
curl -X POST localhost:8000/admin/world/commit-config -H 'X-Admin-Token: ton-token'
```

## 4. Installer et lancer le client 2D (sur ton PC)

```bash
# ton PC a besoin de Python 3.10+ avec tkinter non requis ; seul pygame est ajouté
git clone https://github.com/the-unknown-nc/Mechs   # ou scp depuis le serveur
cd Mechs
python3 -m venv .venv
.venv/bin/pip install -e ".[client]"

.venv/bin/python -m client.app --server http://IP_SERVEUR:8000 --token "ton-token"
```

Contrôles : clic = sélectionner un méca, `F` = suivre, molette/+/- = zoom
(du bloc à la carte entière), ZQSD/flèches = déplacer la caméra, `Tab` = méca
suivant, `E` = éditeur de méchas (palette 1-9, `B` acheter le composant
sélectionné, `ENTREE` construire, `C` effacer).

> Windows : mêmes commandes avec `py -m client.app ...` (ou `.venv\Scripts\python`).

## 5. Mettre à jour le serveur plus tard

```bash
ssh user@IP_SERVEUR
cd ~/Mechs && git pull
sudo systemctl restart mechs
# puis recharger le monde :
curl -X POST localhost:8000/admin/world/load -H 'X-Admin-Token: ton-token' \
     -H 'Content-Type: application/json' -d '{}'
```
