"""Rendu 2D vue de dessus : carte, territoires, méchas en blocs, effets, HUD.

Esthétique industrielle post-apocalyptique : fonds sombres, métaux usés,
couleurs lisibles et contrastées. Aucun asset externe : tout est dessiné
procéduralement (blocs par catégorie de composant) — ressources 100 % originales.
"""

from __future__ import annotations

import math

CATEGORY_COLORS = {
    "structure": (121, 94, 66),
    "armor": (130, 134, 142),
    "engine": (214, 116, 34),
    "movement": (58, 110, 165),
    "weapon": (196, 42, 42),
    "sensor": (52, 188, 178),
    "energy": (222, 190, 52),
    "comms": (86, 168, 84),
    "special": (146, 92, 196),
}

OWNER_PALETTE = [
    (214, 48, 49), (46, 204, 113), (52, 152, 219), (230, 126, 34),
    (155, 89, 182), (26, 188, 156), (241, 196, 15), (149, 165, 166),
    (192, 57, 43), (41, 128, 185),
]

CONDITION_MULT = {"intact": 1.0, "light": 0.8, "damaged": 0.6, "heavy": 0.4}

MECHA_WORLD_SIZE = 12.0  # un méca fait ~12 unités monde (grille 12x12, 1 u/cellule)

BG = (18, 18, 22)
GRID = (30, 30, 36)
ROAD = (70, 65, 58)
NEUTRAL = (60, 60, 66)
TEXT = (220, 220, 220)
ACCENT = (240, 178, 46)


def _mix(c, mult):
    return tuple(int(v * mult) for v in c)


def _owner_color(owner: str | None) -> tuple[int, int, int]:
    if owner is None:
        return NEUTRAL
    return OWNER_PALETTE[hash(owner) % len(OWNER_PALETTE)]


def draw_world(screen, cam, data: dict, *, selected_id: str | None = None,
               font=None, small_font=None) -> None:
    import pygame

    w, h = screen.get_size()
    screen.fill(BG)

    # fond : grille légère visible en zoom proche
    if cam.zoom > 1.5:
        step = int(10 * cam.zoom)
        ox = int((-cam.x * cam.zoom + w / 2) % step)
        oy = int((-cam.y * cam.zoom + h / 2) % step)
        for gx in range(ox, w, step):
            pygame.draw.line(screen, GRID, (gx, 0), (gx, h))
        for gy in range(oy, h, step):
            pygame.draw.line(screen, GRID, (0, gy), (w, gy))

    map_data = data.get("map") or {}
    # territoires : polygones remplis (couleur du propriétaire) + contours
    for d in map_data.get("districts", []):
        pts = [cam.world_to_screen(px, py, w, h) for px, py in d["polygon"]]
        if len(pts) < 3:
            continue
        color = _owner_color(d.get("owner"))
        fill = _mix(color, 0.35)
        pygame.draw.polygon(screen, fill, pts)
        pygame.draw.polygon(screen, _mix(color, 0.8), pts, 2)
        # nom du quartier en zoom moyen
        if font and cam.zoom >= 0.25:
            cx = sum(p[0] for p in pts) / len(pts)
            cy = sum(p[1] for p in pts) / len(pts)
            label = font.render(d["name"], True, _mix(TEXT, 0.65))
            screen.blit(label, (cx - label.get_width() / 2, cy - label.get_height() / 2))

    # routes
    for a, b in map_data.get("roads", []):
        da = next((d for d in map_data.get("districts", []) if d["id"] == a), None)
        db = next((d for d in map_data.get("districts", []) if d["id"] == b), None)
        if da and db:
            pa = _centroid(da["polygon"])
            pb = _centroid(db["polygon"])
            pygame.draw.line(screen, ROAD,
                             cam.world_to_screen(pa[0], pa[1], w, h),
                             cam.world_to_screen(pb[0], pb[1], w, h), 2)

    # POI : petits carrés jaunes (épuisé = sombre)
    for d in map_data.get("districts", []):
        for poi in d.get("pois", []):
            pos = poi.get("pos") or [0, 0]
            sx, sy = cam.world_to_screen(pos[0], pos[1], w, h)
            size = max(2, int(4 * cam.zoom))
            color = (120, 120, 90) if poi.get("depleted") else ACCENT
            pygame.draw.rect(screen, color, (sx - size // 2, sy - size // 2, size, size))

    # épaves : blocs gris
    for wk in data.get("wrecks", []):
        _draw_mecha_blocks(screen, cam, w, h, wk, gray=True)

    # mécas : blocs par composant, assombris selon l'état
    for m in data.get("mechas", []):
        _draw_mecha_blocks(screen, cam, w, h, m,
                           selected=m["id"] == selected_id,
                           outline_only=cam.zoom < 0.12)

    # projectiles : traits courts
    for e in data.get("effects", []):
        sx, sy = cam.world_to_screen(e["x"], e["y"], w, h)
        pygame.draw.circle(screen, (255, 120, 40), (int(sx), int(sy)),
                           max(1, int(1.5 * cam.zoom)))


def _centroid(poly):
    return (sum(p[0] for p in poly) / len(poly), sum(p[1] for p in poly) / len(poly))


def _draw_mecha_blocks(screen, cam, w, h, m, *, selected=False, gray=False,
                       outline_only=False):
    import pygame

    grid_w = m.get("grid_w", 12)
    grid_h = m.get("grid_h", 12)
    px, py = m["pos"]
    left, top = px - grid_w / 2.0, py - grid_h / 2.0
    cell = 1.0
    for part in m.get("parts", []):
        def_id = part["def_id"]
        cat = part.get("category", "structure")
        cond = part.get("condition", "intact")
        mult = 0.35 if gray else CONDITION_MULT.get(cond, 0.5)
        x0, y0 = left + part["x"] * cell, top + part["y"] * cell
        pw = part.get("w", 1)
        ph = part.get("h", 1)
        corners = [(x0, y0), (x0 + pw, y0), (x0 + pw, y0 + ph), (x0, y0 + ph)]
        pts = [cam.world_to_screen(cx, cy, w, h) for cx, cy in corners]
        if outline_only:
            pygame.draw.polygon(screen, (90, 90, 96) if gray else (180, 180, 180), pts, 1)
            continue
        base = (100, 100, 104) if gray else CATEGORY_COLORS.get(cat, (150, 150, 150))
        pygame.draw.polygon(screen, _mix(base, mult), pts)
    if selected:
        size = grid_w * cam.zoom
        sx, sy = cam.world_to_screen(px, py, w, h)
        pygame.draw.rect(screen, ACCENT,
                         (sx - size / 2 - 3, sy - size / 2 - 3, size + 6, size + 6), 2)


def draw_hud(screen, data: dict, cam, *, selected=None, fps: float = 0.0,
             font=None, small_font=None) -> None:
    import pygame

    w, h = screen.get_size()
    if font is None or small_font is None:
        return
    state = data.get("state") or {}
    lines = [
        f"temps monde : {state.get('time', 0):.0f} s   zoom x{cam.zoom:.2f}   {fps:.0f} FPS",
        f"quartiers : {state.get('districts', 0)}   épaves : {state.get('wrecks', 0)}",
    ]
    if selected:
        lines.append(f"sélection : {selected['name']} ({selected['owner']})  "
                     f"PV {selected['total_hp']:.0f}/{selected['max_hp']:.0f}"
                     + ("  [NEUTRALISÉ]" if selected.get("neutralized") else ""))
    else:
        lines.append("clic : sélectionner   F : suivre   Tab : méca suivant   E : éditeur")
    for i, line in enumerate(lines):
        screen.blit(small_font.render(line, True, TEXT), (10, 10 + i * 16))


def draw_editor(screen, editor, catalog, inventory, budget, *, cam, client_ok: bool,
                font=None, small_font=None, status: str = "") -> None:
    """Éditeur superposé : grille centrale, palette à gauche, besoins à droite."""
    import pygame

    w, h = screen.get_size()
    overlay = pygame.Surface((w, h), pygame.SRCALPHA)
    overlay.fill((10, 10, 14, 230))
    screen.blit(overlay, (0, 0))

    cell = 28
    gx, gy = (w - editor.grid_w * cell) // 2, (h - editor.grid_h * cell) // 2
    for i in range(editor.grid_w + 1):
        pygame.draw.line(screen, GRID, (gx + i * cell, gy), (gx + i * cell, gy + editor.grid_h * cell))
    for j in range(editor.grid_h + 1):
        pygame.draw.line(screen, GRID, (gx, gy + j * cell), (gx + editor.grid_w * cell, gy + j * cell))
    for (x, y), def_id in editor.origins.items():
        d = editor.catalog[def_id]
        pygame.draw.rect(screen, CATEGORY_COLORS.get(d["category"], (150, 150, 150)),
                         (gx + x * cell, gy + y * cell, d["w"] * cell - 2, d["h"] * cell - 2))

    # palette
    if small_font:
        screen.blit(small_font.render("PALETTE (1-9, molette)", True, ACCENT), (14, gy - 24))
        for i, def_id in enumerate(editor.order[:12]):
            d = editor.catalog[def_id]
            rect = pygame.Rect(14, gy + i * 26, 12, 12)
            pygame.draw.rect(screen, CATEGORY_COLORS.get(d["category"], (150, 150, 150)), rect)
            mark = "> " if def_id == editor.selected else "  "
            have = inventory.get(def_id, 0)
            screen.blit(small_font.render(
                f"{mark}{d['name'][:22]:24} x{have:<3} {d['price']:.0f}cr",
                True, TEXT), (32, gy + i * 26))

        # besoins
        req = editor.required_parts()
        missing = editor.missing_parts(inventory)
        screen.blit(small_font.render("BESOINS", True, ACCENT), (w - 240, gy - 24))
        row = 0
        for def_id, n in sorted(req.items()):
            d = editor.catalog[def_id]
            have = inventory.get(def_id, 0)
            color = (46, 204, 113) if have >= n else (231, 76, 60)
            screen.blit(small_font.render(
                f"{d['name'][:20]:22} {have}/{n}", True, color), (w - 240, gy + row * 18))
            row += 1
        cost = editor.build_cost(lambda k: editor.catalog[k]["price"])
        screen.blit(small_font.render(f"valeur : {cost:.0f} cr   budget : {budget:.0f} cr",
                                      True, TEXT), (w - 240, gy + row * 18 + 8))
        msg = status or ("ENTREE : construire   C : effacer   E : retour au monde"
                         + ("" if client_ok else "   [serveur injoignable]"))
        screen.blit(small_font.render(msg, True, ACCENT if not status else (231, 76, 60)),
                    (gx, gy + editor.grid_h * cell + 10))
