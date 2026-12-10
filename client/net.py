"""Connexion au serveur : REST en polling (stdlib uniquement).

Le client est volontairement sans dépendance réseau exotique : urllib suffit
pour l'état, la carte, le catalogue, l'inventaire et les actions du joueur.
"""

from __future__ import annotations

import json
import threading
import urllib.parse
import urllib.request


class ApiError(RuntimeError):
    pass


class ServerClient:
    def __init__(self, base_url: str, token: str | None = None, timeout: float = 5.0):
        self.base = base_url.rstrip("/")
        self.token = token
        self.timeout = timeout

    def _request(self, method: str, path: str, body: dict | None = None):
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(self.base + path, data=data, method=method)
        req.add_header("Content-Type", "application/json")
        if self.token:
            req.add_header("X-Admin-Token", self.token)
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                raw = resp.read().decode() or "null"
                return json.loads(raw)
        except urllib.error.HTTPError as e:
            detail = e.read().decode()[:200]
            raise ApiError(f"{method} {path} -> {e.code}: {detail}") from None
        except urllib.error.URLError as e:
            raise ApiError(f"{method} {path} injoignable : {e.reason}") from None

    def get(self, path: str):
        return self._request("GET", path)

    def post(self, path: str, body: dict | None = None):
        return self._request("POST", path, body or {})

    # ---- lectures ----------------------------------------------------
    def get_state(self):
        return self.get("/world/state")

    def get_map(self):
        return self.get("/world/map")

    def get_mechas(self):
        return self.get("/world/mechas")

    def get_wrecks(self):
        return self.get("/world/wrecks")

    def get_effects(self):
        return self.get("/world/effects")

    def get_catalog(self):
        return self.get("/catalog")

    def get_inventory(self):
        return self.get("/inventory")

    def get_missions(self, status: str = "open"):
        return self.get(f"/missions?status={urllib.parse.quote(status)}")

    # ---- actions (token requis) ---------------------------------------
    def buy(self, def_id: str, qty: int = 1):
        q = urllib.parse.urlencode({"def_id": def_id, "qty": qty})
        return self.post(f"/market/buy?{q}")

    def build_mecha(self, layout: list[dict], name: str, district: str | None = None):
        body = {"layout": layout, "name": name}
        if district:
            body["district"] = district
        return self.post("/mechas/build", body)

    def harvest_poi(self, district_id: str, poi_index: int):
        return self.post("/poi/harvest", {"district_id": district_id, "poi_index": poi_index})

    def accept_mission(self, mission_id: str):
        return self.post(f"/missions/{mission_id}/accept?who=player")


class Poller(threading.Thread):
    """Rafraîchit l'état en arrière-plan, sans jamais bloquer le rendu.

    Une erreur réseau est ignorée : la dernière donnée valide reste affichée
    et la boucle retente au prochain cycle.
    """

    def __init__(self, client: ServerClient, interval: float = 0.25):
        super().__init__(daemon=True)
        self.client = client
        self.interval = interval
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._map_loaded = False
        self._data: dict = {
            "state": {}, "map": {"districts": [], "roads": []},
            "mechas": [], "wrecks": [], "effects": [],
        }

    def run(self) -> None:
        while not self._stop.is_set():
            self.poll_once()
            self._stop.wait(self.interval)

    def poll_once(self) -> None:
        try:
            with self._lock:
                current_map = self._data["map"]
            if not self._map_loaded:
                m = self.client.get_map()
                if m.get("districts"):
                    self._map_loaded = True
                    current_map = m
            new_data = {
                "state": self.client.get_state(),
                "map": current_map,
                "mechas": self.client.get_mechas(),
                "wrecks": self.client.get_wrecks(),
                "effects": self.client.get_effects(),
            }
            with self._lock:
                self._data = new_data
        except Exception:
            pass  # serveur momentanément indisponible : on retente

    def snapshot(self) -> dict:
        with self._lock:
            return dict(self._data)

    def stop(self) -> None:
        self._stop.set()
