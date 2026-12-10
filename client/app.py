"""Boucle principale du client 2D.

    python -m client.app --server http://IP:8000 --token SECRET

Contrôles :
  clic           sélectionner un méca        F      suivre la sélection
  molette/+/-    zoomer (ancré souris)       Tab    méca suivant
  ZQSD/flèches   déplacer la caméra          E      éditeur de méchas
  ECHAP          quitter                     C      (éditeur) effacer
                                             ENTREE (éditeur) construire
                                             B      (éditeur) acheter le composant sélectionné
"""

from __future__ import annotations

import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from client.camera import Camera
from client.editor import EditorError, MechaEditor
from client.net import ApiError, Poller, ServerClient
from client import render


def parse_args(argv=None):
    p = argparse.ArgumentParser(description="Client 2D de Mechs")
    p.add_argument("--server", default=os.environ.get("MECHS_SERVER", "http://127.0.0.1:8000"))
    p.add_argument("--token", default=os.environ.get("MECHS_ADMIN_TOKEN"))
    p.add_argument("--width", type=int, default=1280)
    p.add_argument("--height", type=int, default=720)
    return p.parse_args(argv)


def run(argv=None) -> int:
    import pygame

    args = parse_args(argv)
    pygame.init()
    screen = pygame.display.set_mode((args.width, args.height))
    pygame.display.set_caption("Mechs — client 2D")
    clock = pygame.time.Clock()
    font = pygame.font.SysFont("consolas,dejavusansmono,monospace", 16)
    small_font = pygame.font.SysFont("consolas,dejavusansmono,monospace", 13)

    client = ServerClient(args.server, args.token)
    poller = Poller(client)
    poller.start()

    cam = Camera()
    editor: MechaEditor | None = None
    catalog: list[dict] = []
    selected_id: str | None = None
    editor_status = ""
    frame = 0
    fps = 0.0

    running = True
    while running:
        dt = clock.tick(60) / 1000.0
        fps = clock.get_fps()
        frame += 1
        data = poller.snapshot()
        mechas = data.get("mechas", [])

        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                running = False
            elif event.type == pygame.KEYDOWN:
                if event.key == pygame.K_ESCAPE:
                    if editor is not None:
                        editor = None
                    else:
                        running = False
                elif event.key in (pygame.K_PLUS, pygame.K_KP_PLUS, pygame.K_EQUALS):
                    cam.zoom_factor(1.25, (args.width / 2, args.height / 2), args.width, args.height)
                elif event.key in (pygame.K_MINUS, pygame.K_KP_MINUS):
                    cam.zoom_factor(0.8, (args.width / 2, args.height / 2), args.width, args.height)
                elif event.key == pygame.K_TAB and mechas:
                    ids = [m["id"] for m in mechas]
                    cur = ids.index(selected_id) + 1 if selected_id in ids else 0
                    selected_id = ids[cur % len(ids)]
                elif event.key == pygame.K_f and selected_id:
                    target = next((m for m in mechas if m["id"] == selected_id), None)
                    if target:
                        cam.follow(target["pos"], selected_id)
                elif event.key == pygame.K_e:
                    if editor is None:
                        if not catalog:
                            try:
                                catalog = client.get_catalog()
                            except ApiError:
                                catalog = []
                        editor = MechaEditor(catalog)
                        editor_status = ""
                    else:
                        editor = None
                elif editor is not None:
                    if pygame.K_1 <= event.key <= pygame.K_9:
                        editor.select_index(event.key - pygame.K_1)
                    elif event.key == pygame.K_c:
                        editor.clear()
                    elif event.key == pygame.K_b:
                        try:
                            client.buy(editor.selected)
                            editor_status = f"acheté : {editor.selected}"
                        except ApiError as e:
                            editor_status = str(e)[:80]
                    elif event.key == pygame.K_RETURN:
                        layout = editor.layout()
                        if not layout:
                            editor_status = "grille vide"
                        else:
                            try:
                                res = client.build_mecha(layout, editor.name)
                                editor_status = f"construit : {res['mecha']}"
                                editor = None
                            except ApiError as e:
                                editor_status = str(e)[:90]
            elif event.type == pygame.MOUSEWHEEL:
                cam.zoom_factor(1.15 ** event.y, pygame.mouse.get_pos(), args.width, args.height)
            elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                if editor is not None:
                    cell = _editor_cell(event.pos, editor, args.width, args.height)
                    if cell:
                        try:
                            editor.place(*cell)
                            editor_status = ""
                        except EditorError as e:
                            editor_status = str(e)
                else:
                    selected_id = _pick_mecha(event.pos, mechas, cam,
                                              args.width, args.height)

        # déplacement continu (clavier)
        keys = pygame.key.get_pressed()
        pan_speed = 600.0 * dt
        if keys[pygame.K_LEFT] or keys[pygame.K_q]:
            cam.pan_pixels(-pan_speed, 0)
        if keys[pygame.K_RIGHT] or keys[pygame.K_d]:
            cam.pan_pixels(pan_speed, 0)
        if keys[pygame.K_UP] or keys[pygame.K_z]:
            cam.pan_pixels(0, -pan_speed)
        if keys[pygame.K_DOWN] or keys[pygame.K_s]:
            cam.pan_pixels(0, pan_speed)

        # suivi de la sélection
        if cam.follow_id:
            target = next((m for m in mechas if m["id"] == cam.follow_id), None)
            if target:
                cam.follow(target["pos"])
            else:
                cam.follow_id = None

        if editor is None:
            render.draw_world(screen, cam, data, selected_id=selected_id,
                              font=small_font)
            selected = next((m for m in mechas if m["id"] == selected_id), None)
            render.draw_hud(screen, data, cam, selected=selected, fps=fps,
                            font=font, small_font=small_font)
        else:
            render.draw_world(screen, cam, data, selected_id=selected_id)
            inventory = {}
            budget = 0.0
            try:
                inv = client.get_inventory()
                inventory = {p["def_id"]: p["count"] for p in inv["parts"]}
                budget = inv["budget"]
            except ApiError:
                pass
            render.draw_editor(screen, editor, catalog, inventory, budget,
                               cam=cam, client_ok=True, font=font,
                               small_font=small_font, status=editor_status)

        pygame.display.flip()

    poller.stop()
    pygame.quit()
    return 0


def _pick_mecha(mouse_pos, mechas, cam, w, h):
    best, best_d = None, 24.0
    for m in mechas:
        sx, sy = cam.world_to_screen(m["pos"][0], m["pos"][1], w, h)
        d = math_dist(mouse_pos, (sx, sy))
        if d < best_d:
            best, best_d = m["id"], d
    return best


def _editor_cell(mouse_pos, editor, w, h, cell=28):
    gx = (w - editor.grid_w * cell) // 2
    gy = (h - editor.grid_h * cell) // 2
    x = (mouse_pos[0] - gx) // cell
    y = (mouse_pos[1] - gy) // cell
    if 0 <= x < editor.grid_w and 0 <= y < editor.grid_h:
        return (int(x), int(y))
    return None


def math_dist(a, b) -> float:
    return ((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2) ** 0.5


if __name__ == "__main__":
    sys.exit(run())
