"""Serveur : API d'administration du monde + WebSocket client.

Le serveur ne fait AUCUN rendu graphique : il simule, persiste et diffuse l'état.
Démarrage :
    uvicorn mechs.server:app --host 0.0.0.0 --port 8000
Boucle temps réel automatique (monde vivant hors connexion) :
    MECHS_AUTOTICK=1 uvicorn mechs.server:app --host 0.0.0.0 --port 8000
"""

from __future__ import annotations

import asyncio
import json
import os
import random
import secrets
import uuid
from dataclasses import asdict

from fastapi import Depends, FastAPI, Header, HTTPException, WebSocket, WebSocketDisconnect
from pydantic import BaseModel, Field

from . import admin, config as cfg, economy, engine, factions, missions, persistence, poi as poi_mod
from .mecha import Blueprint, BuildError, InsufficientParts
from .world import World, create_world

DEFAULT_SAVE_PATH = os.environ.get("MECHS_SAVE_PATH", "data/world.json")


def require_token(x_admin_token: str | None = Header(default=None)) -> None:
    """Authentification : si MECHS_ADMIN_TOKEN est défini, toutes les actions
    d'administration et d'écriture exigent l'en-tête X-Admin-Token.
    Les lectures d'état (état, carte, missions) restent ouvertes pour le client."""
    token = os.environ.get("MECHS_ADMIN_TOKEN")
    if token and not secrets.compare_digest(token, x_admin_token or ""):
        raise HTTPException(401, "token administrateur requis (en-tête X-Admin-Token)")


class WorldStore:
    worlds: dict = {}
    world: World | None = None
    sim: engine.Simulation | None = None

    @classmethod
    def attach(cls, world: World) -> None:
        cls.worlds[world.id] = world
        cls.world = world
        cls.sim = engine.Simulation(world)

    @classmethod
    def switch(cls, world_id: str) -> None:
        if world_id not in cls.worlds:
            raise HTTPException(404, "monde inconnu")
        cls.attach(cls.worlds[world_id])

    @classmethod
    def require(cls) -> tuple[World, engine.Simulation]:
        if cls.world is None or cls.sim is None:
            raise HTTPException(404, "aucun monde chargé : POST /admin/world")
        return cls.world, cls.sim


class CreateWorldBody(BaseModel):
    seed: int | None = None
    n_districts: int = Field(default=24, ge=4, le=400)
    width: float = Field(default=2000.0, gt=0)
    height: float = Field(default=2000.0, gt=0)


class BlueprintBody(BaseModel):
    id: str
    name: str
    grid_w: int = cfg.GRID_W
    grid_h: int = cfg.GRID_H
    layout: list[dict]
    tested: bool = False
    validated: bool = False


class GangBody(BaseModel):
    name: str
    traits: list[str] = []
    budget: float = 5000.0
    base_district: str | None = None


class TerritoryBody(BaseModel):
    district_id: str
    owner: str | None


class TickBody(BaseModel):
    dt: float = 1.0
    count: int = Field(default=1, ge=1, le=10000)


class SaveBody(BaseModel):
    path: str = DEFAULT_SAVE_PATH


def world_summary(w: World) -> dict:
    return {
        "id": w.id, "seed": w.seed, "time": round(w.time, 2),
        "tick": w.tick_count, "paused": w.paused,
        "districts": len(w.districts),
        "territory": {gid: len(g.territory) for gid, g in w.gangs.items()},
        "gangs": {gid: {"name": g.name, "traits": g.traits, "budget": round(w.budget_of(gid), 2)}
                  for gid, g in w.gangs.items()},
        "mechas": {"total": len([m for m in w.mechas.values() if not m.destroyed]),
                   "destroyed": len([m for m in w.mechas.values() if m.destroyed])},
        "wrecks": len(w.wrecks),
        "auctions": {aid: a.public_view() for aid, a in w.auctions.items() if not a.closed},
        "recent_events": w.events[-10:],
    }


def create_app() -> FastAPI:
    app = FastAPI(title="Mechs Server", version="0.1.0")

    # ---------------- monde ----------------
    @app.post("/admin/world", dependencies=[Depends(require_token)])
    def create_world_ep(body: CreateWorldBody):
        seed = body.seed if body.seed is not None else random.SystemRandom().randint(0, 2**31 - 1)
        w = create_world(seed, n_districts=body.n_districts,
                         width=body.width, height=body.height)
        WorldStore.attach(w)
        w.append_event("world_created", seed=seed)
        return {"seed": seed, "districts": len(w.districts), "summary": world_summary(w)}

    @app.post("/admin/world/pause", dependencies=[Depends(require_token)])
    def pause():
        w, _ = WorldStore.require()
        w.paused = True
        return {"paused": True}

    @app.post("/admin/world/resume", dependencies=[Depends(require_token)])
    def resume():
        w, _ = WorldStore.require()
        w.paused = False
        return {"paused": False}

    @app.post("/admin/tick", dependencies=[Depends(require_token)])
    def tick(body: TickBody):
        w, sim = WorldStore.require()
        for _ in range(body.count):
            sim.tick(body.dt)
        return world_summary(w)

    @app.post("/admin/world/save", dependencies=[Depends(require_token)])
    def save(body: SaveBody):
        w, _ = WorldStore.require()
        persistence.save_to_file(w, body.path)
        return {"saved": body.path}

    @app.post("/admin/world/load", dependencies=[Depends(require_token)])
    def load(body: SaveBody):
        w = persistence.load_from_file(body.path)
        WorldStore.attach(w)
        return {"loaded": body.path, "summary": world_summary(w)}

    @app.get("/admin/worlds")
    def list_worlds():
        return {"worlds": sorted(WorldStore.worlds), "active": WorldStore.world.id
                if WorldStore.world else None}

    @app.post("/admin/world/switch", dependencies=[Depends(require_token)])
    def switch_world(body: dict):
        WorldStore.switch(body.get("world_id", ""))
        return {"active": WorldStore.world.id}

    @app.post("/admin/world/duplicate", dependencies=[Depends(require_token)])
    def duplicate_world(body: dict):
        w, _ = WorldStore.require()
        new_id = body.get("world_id") or f"{w.id}-copy"
        if new_id in WorldStore.worlds:
            raise HTTPException(409, "un monde porte déjà ce nom")
        copy = admin.duplicate(w, new_id)
        WorldStore.worlds[new_id] = copy
        return {"duplicated": new_id, "worlds": sorted(WorldStore.worlds)}

    @app.post("/admin/world/regenerate", dependencies=[Depends(require_token)])
    def regenerate_world(body: dict):
        w, _ = WorldStore.require()
        try:
            admin.regenerate(w, body.get("what", ""), body.get("seed"))
        except ValueError as e:
            raise HTTPException(400, str(e))
        return {"what": body.get("what"), "summary": world_summary(w)}

    @app.post("/admin/world/commit-config", dependencies=[Depends(require_token)])
    def commit_config_ep():
        w, _ = WorldStore.require()
        admin.commit_config(w)
        return {"committed": True}

    @app.post("/admin/world/reset", dependencies=[Depends(require_token)])
    def reset_world_ep():
        w, _ = WorldStore.require()
        try:
            restored = admin.reset_world(w)
        except ValueError as e:
            raise HTTPException(400, str(e))
        WorldStore.attach(restored)
        return {"reset": True, "summary": world_summary(restored)}

    @app.post("/admin/simulate-test", dependencies=[Depends(require_token)])
    def simulate_test(body: dict):
        w, _ = WorldStore.require()
        return admin.test_simulation(w, days=float(body.get("days", 2.0)),
                                     dt=float(body.get("dt", 60.0)))

    @app.get("/admin/preview", dependencies=[Depends(require_token)])
    def preview_world():
        w, _ = WorldStore.require()
        return admin.preview(w)

    @app.get("/world/state")
    def state():
        w, _ = WorldStore.require()
        return world_summary(w)

    @app.get("/world/map")
    def map_ep():
        w, _ = WorldStore.require()
        return {
            "seed": w.seed, "width": w.width, "height": w.height,
            "districts": [d.to_dict() for d in w.districts.values()],
            "roads": [list(r) for r in w.roads],
        }

    # ---------------- administration ----------------
    @app.post("/admin/blueprints", dependencies=[Depends(require_token)])
    def add_blueprint(body: BlueprintBody):
        w, _ = WorldStore.require()
        bp = Blueprint(id=body.id, name=body.name, grid_w=body.grid_w, grid_h=body.grid_h,
                       layout=body.layout, tested=body.tested, validated=body.validated)
        bp.validate()
        w.blueprints[bp.id] = bp
        return {"blueprint": bp.to_dict()}

    @app.post("/admin/blueprints/{bp_id}/validate", dependencies=[Depends(require_token)])
    def validate_blueprint(bp_id: str, tested: bool = False):
        w, _ = WorldStore.require()
        bp = w.blueprints[bp_id]
        bp.validated = True
        bp.tested = tested or bp.tested
        return bp.to_dict()

    @app.post("/admin/gangs", dependencies=[Depends(require_token)])
    def add_gang_ep(body: GangBody):
        w, _ = WorldStore.require()
        gang = factions.add_gang(w, body.name, body.traits, body.budget, body.base_district)
        return gang.to_dict()

    @app.post("/admin/gangs/{gang_id}/blueprint/{bp_id}", dependencies=[Depends(require_token)])
    def assign_bp(gang_id: str, bp_id: str):
        w, _ = WorldStore.require()
        factions.assign_blueprint(w, gang_id, bp_id)
        return {"ok": True}

    @app.post("/admin/territory", dependencies=[Depends(require_token)])
    def set_territory(body: TerritoryBody):
        w, _ = WorldStore.require()
        d = w.districts[body.district_id]
        if body.owner is not None and body.owner != cfg.PLAYER_ID \
                and body.owner not in w.gangs:
            raise HTTPException(404, "gang inconnu")
        d.owner = body.owner
        w.append_event("territory_assigned", district=d.id, owner=body.owner)
        return d.to_dict()

    # ---------------- économie (joueur) ----------------
    @app.post("/market/buy", dependencies=[Depends(require_token)])
    def market_buy(def_id: str, qty: int = 1, buyer: str = cfg.PLAYER_ID):
        w, _ = WorldStore.require()
        total = w.market.buy(w, buyer, def_id, qty)
        return {"total": total, "budget": round(w.budget_of(buyer), 2)}

    @app.post("/auctions", dependencies=[Depends(require_token)])
    def auction_list(seller: str, kind: str, item_ids: list[str], start_price: float,
                     duration: float = 300.0):
        w, _ = WorldStore.require()
        a = economy.list_auction(w, seller, kind, item_ids, start_price, duration)
        return a.public_view()

    @app.post("/auctions/{aid}/bid", dependencies=[Depends(require_token)])
    def auction_bid(aid: str, bidder: str, amount: float):
        w, _ = WorldStore.require()
        economy.place_bid(w, aid, bidder, amount)
        return w.auctions[aid].public_view()

    # ---------------- lectures client 2D ----------------
    @app.get("/catalog")
    def catalog_ep():
        from .catalog import all_defs
        return [asdict(d) for d in all_defs()]

    @app.get("/inventory")
    def inventory_ep():
        w, _ = WorldStore.require()
        from collections import Counter
        inv = [p for p in w.inventory(cfg.PLAYER_ID) if not p.is_destroyed]
        counts = Counter(p.def_id for p in inv)
        return {
            "budget": round(w.budget_of(cfg.PLAYER_ID), 2),
            "parts": [{"def_id": k, "count": v,
                       "hp_fractions": [round(p.hp_fraction, 2) for p in inv
                                        if p.def_id == k]}
                      for k, v in sorted(counts.items())],
        }

    @app.get("/world/mechas")
    def world_mechas_ep():
        w, _ = WorldStore.require()
        from . import catalog as cat_mod
        out = []
        for m in w.mechas.values():
            if m.destroyed:
                continue
            out.append({
                "id": m.id, "name": m.name, "owner": m.owner,
                "pos": list(m.pos), "district": m.district,
                "grid_w": m.grid_w, "grid_h": m.grid_h,
                "neutralized": m.is_neutralized(),
                "total_hp": round(m.total_hp(), 1), "max_hp": round(m.max_hp(), 1),
                "parts": [{"def_id": p.def_id, "x": getattr(p, "_x", 0),
                           "y": getattr(p, "_y", 0), "condition": p.condition,
                           "category": cat_mod.get(p.def_id).category,
                           "w": cat_mod.get(p.def_id).w, "h": cat_mod.get(p.def_id).h,
                           "hp_fraction": round(p.hp_fraction, 2)} for p in m.parts],
            })
        return out

    @app.get("/world/wrecks")
    def world_wrecks_ep():
        w, _ = WorldStore.require()
        from . import catalog as cat_mod
        return [{"id": wk["id"], "name": wk["name"], "pos": wk["pos"],
                 "district": wk.get("district"), "expires_at": wk["expires_at"],
                 "parts": [{"def_id": pd["def_id"], "x": pd.get("x", 0), "y": pd.get("y", 0),
                            "condition": "destroyed" if pd["hp"] <= 0 else "damaged",
                            "category": cat_mod.get(pd["def_id"]).category,
                            "w": cat_mod.get(pd["def_id"]).w, "h": cat_mod.get(pd["def_id"]).h}
                           for pd in wk["parts"]]}
                for wk in w.wrecks.values()]

    @app.get("/world/effects")
    def world_effects_ep():
        w, _ = WorldStore.require()
        return [{"x": p["x"], "y": p["y"], "tx": None, "ty": None,
                 "target": p["target"], "def_id": p["def_id"]}
                for p in w.runtime.get("_projectiles", [])]

    @app.post("/mechas/build", dependencies=[Depends(require_token)])
    def build_mecha_ep(body: dict):
        """Le joueur construit un méca : le layout devient un plan, les pièces
        physiques de son inventaire sont consommées."""
        w, _ = WorldStore.require()
        layout = body.get("layout") or []
        if not layout:
            raise HTTPException(400, "layout vide")
        bp = Blueprint(id=body.get("blueprint_id") or f"bp-player-{uuid.uuid4().hex[:8]}",
                       name=body.get("name") or "Méca du nomade",
                       grid_w=int(body.get("grid_w", cfg.GRID_W)),
                       grid_h=int(body.get("grid_h", cfg.GRID_H)),
                       layout=layout, tested=True, validated=True)
        try:
            bp.validate()
        except BuildError as e:
            raise HTTPException(400, str(e))
        w.blueprints[bp.id] = bp
        try:
            m = bp.build(w.inventory(cfg.PLAYER_ID), mecha_id=f"m-{uuid.uuid4().hex[:8]}",
                         name=bp.name, owner=cfg.PLAYER_ID, time=w.time)
        except InsufficientParts as e:
            raise HTTPException(400, f"pièces insuffisantes : {e}")
        district = body.get("district") or (w.focus or {}).get("district")
        if district and district in w.districts:
            m.district = district
            poly = w.districts[district].polygon
            if poly:
                m.pos = (poly[0][0], poly[0][1])
        w.mechas[m.id] = m
        w.append_event("mecha_built", gang=cfg.PLAYER_ID, mecha=m.id, blueprint=bp.id)
        return {"mecha": m.id, "blueprint": bp.id, "district": m.district}

    # ---------------- POI : exploitation par le joueur ----------------
    @app.post("/poi/harvest", dependencies=[Depends(require_token)])
    def poi_harvest(body: dict):
        w, _ = WorldStore.require()
        d = w.districts.get(str(body.get("district_id", "")))
        if d is None:
            raise HTTPException(404, "quartier inconnu")
        try:
            idx = int(body.get("poi_index", 0))
        except (TypeError, ValueError):
            raise HTTPException(400, "poi_index invalide")
        if idx < 0 or idx >= len(d.pois):
            raise HTTPException(404, "POI introuvable")
        if not any(m.owner == cfg.PLAYER_ID for m in w.mechas_in(d.id)):
            raise HTTPException(400, "aucun méca du joueur dans ce quartier")
        result = poi_mod.harvest(w, d, d.pois[idx], cfg.PLAYER_ID)
        if result is None:
            raise HTTPException(400, "POI épuisé")
        return result

    # ---------------- missions (joueur) ----------------
    @app.get("/missions")
    def list_missions(status: str = "open"):
        w, _ = WorldStore.require()
        return [m.to_dict() for m in w.missions.values() if m.status == status]

    @app.post("/missions/{mission_id}/accept", dependencies=[Depends(require_token)])
    def accept_mission_ep(mission_id: str, who: str = cfg.PLAYER_ID):
        w, _ = WorldStore.require()
        try:
            m = missions.accept_mission(w, mission_id, who)
        except ValueError as e:
            raise HTTPException(400, str(e))
        return m.to_dict()

    # ---------------- WebSocket ----------------
    @app.websocket("/ws")
    async def ws(ws: WebSocket):
        await ws.accept()
        try:
            while True:
                w = WorldStore.world
                if w is not None:
                    await ws.send_text(json.dumps(world_summary(w)))
                await asyncio.sleep(1.0)
        except WebSocketDisconnect:
            return

    # ---------------- boucle temps réel optionnelle ----------------
    @app.on_event("startup")
    async def startup():
        if os.environ.get("MECHS_AUTOTICK") == "1":
            async def loop():
                while True:
                    if WorldStore.sim is not None:
                        try:
                            WorldStore.sim.tick(1.0)
                        except Exception:
                            pass
                    await asyncio.sleep(1.0)
            asyncio.create_task(loop())

    return app


app = create_app()
