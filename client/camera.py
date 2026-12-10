"""Caméra 2D vue de dessus : zoom sans limite de détail, pan, suivi.

Le zoom ne modifie jamais la taille réelle des objets : il ne fait que
changer le nombre de pixels par unité monde.
"""

from __future__ import annotations


def _clamp(v, lo, hi):
    return max(lo, min(hi, v))


class Camera:
    def __init__(self, map_w: float = 2000.0, map_h: float = 2000.0):
        self.map_w = map_w
        self.map_h = map_h
        self.x = map_w / 2.0
        self.y = map_h / 2.0
        self.zoom = 0.32           # pixels par unité monde
        self.min_zoom = 0.05       # carte entière
        self.max_zoom = 8.0        # très près : blocs et équipements
        self.follow_id: str | None = None

    # ---- conversions -------------------------------------------------
    def world_to_screen(self, wx: float, wy: float, w: int, h: int) -> tuple[float, float]:
        return ((wx - self.x) * self.zoom + w / 2.0,
                (wy - self.y) * self.zoom + h / 2.0)

    def screen_to_world(self, sx: float, sy: float, w: int, h: int) -> tuple[float, float]:
        return ((sx - w / 2.0) / self.zoom + self.x,
                (sy - h / 2.0) / self.zoom + self.y)

    # ---- mouvements ----------------------------------------------------
    def pan_pixels(self, dx: float, dy: float) -> None:
        """Déplacement libre ; annule le suivi."""
        self.follow_id = None
        self.x = _clamp(self.x - dx / self.zoom, 0.0, self.map_w)
        self.y = _clamp(self.y - dy / self.zoom, 0.0, self.map_h)

    def zoom_factor(self, factor: float, mouse: tuple[float, float],
                    w: int, h: int) -> None:
        """Zoom ancré sur le point sous la souris : ce point reste fixe."""
        before = self.screen_to_world(mouse[0], mouse[1], w, h)
        self.zoom = _clamp(self.zoom * factor, self.min_zoom, self.max_zoom)
        after = self.screen_to_world(mouse[0], mouse[1], w, h)
        self.x += before[0] - after[0]
        self.y += before[1] - after[1]
        self.x = _clamp(self.x, 0.0, self.map_w)
        self.y = _clamp(self.y, 0.0, self.map_h)

    def follow(self, pos: tuple[float, float], mecha_id: str | None = None) -> None:
        self.x = _clamp(pos[0], 0.0, self.map_w)
        self.y = _clamp(pos[1], 0.0, self.map_h)
        if mecha_id is not None:
            self.follow_id = mecha_id

    def break_follow(self) -> None:
        self.follow_id = None
