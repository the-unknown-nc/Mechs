"""Éditeur de méchas : grille, palette, placement, validation, construction.

Logique pure (testable sans affichage). L'affichage est dans render.py.
Un plan du joueur ne nécessite ni test ni validation : ces contraintes
s'appliquent uniquement aux plans destinés aux factions (Bot Workshop).
"""

from __future__ import annotations


class EditorError(ValueError):
    pass


class MechaEditor:
    def __init__(self, catalog: list[dict], grid_w: int = 12, grid_h: int = 12,
                 name: str = "Méca du nomade"):
        self.catalog = {d["id"]: d for d in catalog}
        self.order = [d["id"] for d in catalog]
        self.grid_w = grid_w
        self.grid_h = grid_h
        self.name = name
        self.selected: str = self.order[0] if self.order else ""
        self.origins: dict[tuple[int, int], str] = {}   # (x, y) -> def_id
        self.cells: set[tuple[int, int]] = set()        # cellules couvertes

    # ---- palette -------------------------------------------------------
    def select(self, def_id: str) -> None:
        if def_id not in self.catalog:
            raise EditorError(f"composant inconnu : {def_id}")
        self.selected = def_id

    def select_index(self, index: int) -> None:
        if 0 <= index < len(self.order):
            self.selected = self.order[index]

    # ---- placement ------------------------------------------------------
    def _footprint(self, def_id: str, x: int, y: int) -> list[tuple[int, int]]:
        d = self.catalog[def_id]
        return [(x + dx, y + dy) for dx in range(d["w"]) for dy in range(d["h"])]

    def place(self, x: int, y: int) -> None:
        """Place le composant sélectionné ; sur une pièce déjà posée, retire
        cette pièce (comportement pince)."""
        hit = self._origin_at(x, y)
        if hit is not None:
            self.remove(x, y)
            return
        if self.selected not in self.catalog:
            raise EditorError("aucun composant sélectionné")
        cells = self._footprint(self.selected, x, y)
        for cx, cy in cells:
            if not (0 <= cx < self.grid_w and 0 <= cy < self.grid_h):
                raise EditorError(f"hors grille en ({cx},{cy})")
            if (cx, cy) in self.cells:
                raise EditorError(f"chevauchement en ({cx},{cy})")
        self.origins[(x, y)] = self.selected
        self.cells.update(cells)

    def remove(self, x: int, y: int) -> None:
        origin = self._origin_at(x, y)
        if origin is None:
            return
        def_id = self.origins.pop(origin)
        for cell in self._footprint(def_id, *origin):
            self.cells.discard(cell)

    def _origin_at(self, x: int, y: int) -> tuple[int, int] | None:
        for (ox, oy), def_id in self.origins.items():
            if (x, y) in self._footprint(def_id, ox, oy):
                return (ox, oy)
        return None

    def clear(self) -> None:
        self.origins.clear()
        self.cells.clear()

    # ---- plan ------------------------------------------------------------
    def layout(self) -> list[dict]:
        return [{"def_id": def_id, "x": x, "y": y}
                for (x, y), def_id in sorted(self.origins.items())]

    def required_parts(self) -> dict[str, int]:
        req: dict[str, int] = {}
        for entry in self.layout():
            req[entry["def_id"]] = req.get(entry["def_id"], 0) + 1
        return req

    def missing_parts(self, inventory: dict[str, int]) -> dict[str, int]:
        req = self.required_parts()
        return {k: v - inventory.get(k, 0) for k, v in req.items()
                if v > inventory.get(k, 0)}

    def build_cost(self, price_of) -> float:
        return sum(price_of(k) * v for k, v in self.required_parts().items())
