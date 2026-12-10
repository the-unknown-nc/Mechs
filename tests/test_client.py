"""Tests : client 2D — caméra, éditeur, polling, rendu headless."""

import os
import threading

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")

import pytest

from client.camera import Camera
from client.editor import EditorError, MechaEditor

CATALOG = [
    {"id": "autocannon", "name": "Canon automatique", "category": "weapon",
     "w": 1, "h": 1, "price": 400},
    {"id": "reactor", "name": "Réacteur", "category": "energy",
     "w": 2, "h": 1, "price": 1000},
    {"id": "wheels", "name": "Roues", "category": "movement",
     "w": 1, "h": 1, "price": 100},
]


# ---------------------------------------------------------------- caméra
def test_camera_roundtrip():
    cam = Camera(2000, 2000)
    cam.x, cam.y, cam.zoom = 500.0, 700.0, 1.5
    sx, sy = cam.world_to_screen(520, 680, 1280, 720)
    wx, wy = cam.screen_to_world(sx, sy, 1280, 720)
    assert (wx, wy) == pytest.approx((520, 680))


def test_zoom_anchors_mouse_point():
    cam = Camera(2000, 2000)
    cam.x, cam.y, cam.zoom = 500.0, 500.0, 1.0
    mouse = (900, 400)
    before = cam.screen_to_world(*mouse, 1280, 720)
    cam.zoom_factor(2.0, mouse, 1280, 720)
    after = cam.screen_to_world(*mouse, 1280, 720)
    assert after == pytest.approx(before)  # le point sous la souris ne bouge pas
    assert cam.zoom == 2.0


def test_zoom_clamped():
    cam = Camera(2000, 2000)
    cam.zoom_factor(1e9, (0, 0), 100, 100)
    assert cam.zoom == cam.max_zoom
    cam.zoom_factor(1e-9, (0, 0), 100, 100)
    assert cam.zoom == cam.min_zoom


def test_pan_cancels_follow_and_clamps():
    cam = Camera(1000, 1000)
    cam.follow((500, 500), "m1")
    cam.pan_pixels(2000, 0)  # sortie de carte à gauche
    assert cam.follow_id is None
    assert cam.x == 0.0


def test_follow_sets_center():
    cam = Camera(2000, 2000)
    cam.follow((123.0, 456.0), "m9")
    assert (cam.x, cam.y) == (123.0, 456.0)
    assert cam.follow_id == "m9"


# ---------------------------------------------------------------- éditeur
def test_editor_place_and_pinch_remove():
    ed = MechaEditor(CATALOG)
    ed.select("autocannon")
    ed.place(2, 2)
    assert ed.required_parts() == {"autocannon": 1}
    ed.place(2, 2)  # re-clic = retrait (pince)
    assert ed.required_parts() == {}


def test_editor_multi_cell_component():
    ed = MechaEditor(CATALOG)
    ed.select("reactor")
    ed.place(0, 0)
    assert ed.required_parts() == {"reactor": 1}
    ed.place(1, 0)  # clic sur l'extension = retrait de la pièce (pince)
    assert ed.required_parts() == {}


def test_editor_overlap_raises_when_footprint_hits_existing_piece():
    ed = MechaEditor(CATALOG, grid_w=6, grid_h=4)
    ed.select("wheels")
    ed.place(3, 0)
    ed.select("reactor")
    with pytest.raises(EditorError):
        ed.place(2, 0)  # l'empreinte 2x1 couvre (3,0) déjà occupé


def test_editor_bounds_and_overlap():
    ed = MechaEditor(CATALOG, grid_w=4, grid_h=4)
    ed.select("reactor")
    with pytest.raises(EditorError):
        ed.place(3, 0)  # l'empreinte 2x1 déborde à droite
    ed.place(2, 0)      # occupe (2,0) et (3,0)
    ed.select("autocannon")
    ed.place(0, 0)
    # cliquer une cellule couverte retire la pièce (pince), pas d'erreur
    ed.place(2, 0)
    assert ed.required_parts() == {"autocannon": 1}
    # filet de sécurité : un composant 2x1 posé juste avant un occupant lève bien
    ed.clear()
    ed.select("wheels")
    ed.place(1, 0)
    ed.select("reactor")
    with pytest.raises(EditorError):
        ed.place(0, 0)  # l'empreinte (0,0)-(1,0) couvre (1,0)... pince ? non : (0,0) libre
    assert ed.required_parts() == {"wheels": 1}


def test_editor_missing_parts_vs_inventory():
    ed = MechaEditor(CATALOG)
    ed.select("autocannon")
    ed.place(0, 0)
    ed.select("reactor")
    ed.place(2, 0)
    missing = ed.missing_parts({"autocannon": 2})
    assert missing == {"reactor": 1}


def test_editor_layout_matches_required():
    ed = MechaEditor(CATALOG)
    ed.select("wheels")
    ed.place(0, 0)
    ed.place(3, 3)
    ed.select("autocannon")
    ed.place(5, 5)
    layout = ed.layout()
    assert len(layout) == 3
    assert {"def_id": "wheels", "x": 0, "y": 0} in layout


# ---------------------------------------------------------------- polling
class DummyClient:
    def __init__(self):
        self.calls = 0

    def get_map(self):
        return {"districts": [{"id": "d0", "polygon": [(0, 0), (1, 0), (1, 1)]}],
                "roads": []}

    def get_state(self):
        return {"time": self.calls}

    def get_mechas(self):
        self.calls += 1
        return [{"id": "m1", "pos": [1, 1]}]

    def get_wrecks(self):
        return []

    def get_effects(self):
        return []


def test_poller_updates_snapshot():
    from client.net import Poller
    p = Poller(DummyClient(), interval=0.01)
    assert p.snapshot()["mechas"] == []
    p.poll_once()
    snap = p.snapshot()
    assert snap["state"] == {"time": 0}
    assert snap["mechas"][0]["id"] == "m1"
    assert snap["map"]["districts"]
    p.poll_once()
    assert p.snapshot()["state"]["time"] == 1


def test_poller_survives_network_errors():
    from client.net import Poller

    class Flaky(DummyClient):
        def get_state(self):
            raise ConnectionError("boom")

    p = Poller(Flaky(), interval=0.01)
    p.poll_once()  # ne doit pas lever
    assert p.snapshot()["mechas"] == []


# ---------------------------------------------------------------- rendu headless
def test_render_smoke_headless():
    pygame = pytest.importorskip("pygame")
    from client import render
    screen = pygame.Surface((320, 200))
    cam = Camera(100, 100)
    cam.zoom = 1.0
    data = {
        "map": {"districts": [{"id": "d0", "name": "Test", "owner": "g1",
                               "polygon": [(0, 0), (50, 0), (50, 50), (0, 50)],
                               "pois": [{"pos": [10, 10]}]}], "roads": []},
        "mechas": [{"id": "m1", "name": "M", "owner": "g1", "pos": (25, 25),
                    "grid_w": 12, "grid_h": 12,
                    "parts": [{"def_id": "autocannon", "x": 0, "y": 0,
                               "condition": "intact", "category": "weapon",
                               "w": 1, "h": 1}]}],
        "wrecks": [], "effects": [],
    }
    render.draw_world(screen, cam, data, selected_id="m1")
    render.draw_hud(screen, data, cam, selected=data["mechas"][0], fps=60)
    # pas d'exception : le rendu headless fonctionne
