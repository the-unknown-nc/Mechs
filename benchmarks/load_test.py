"""Test de charge : monde étendu, 10 gangs, ~200 mécas.

Mesure temps/tick et mémoire RSS maximale. Usage :
    python benchmarks/load_test.py --districts 60 --gangs 10 --mechas 200 --ticks 600
"""

import argparse
import os
import resource
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from mechs import factions
from mechs.engine import Simulation
from mechs.factions import add_gang, assign_blueprint
from mechs.mecha import new_uid
from mechs.world import create_world
from tests.conftest import make_blueprint, make_part


def build_world(n_districts: int, n_gangs: int, n_mechas: int):
    w = create_world(seed=99, n_districts=n_districts, width=6000.0, height=6000.0)
    layout = [("autocannon", 0, 0), ("autocannon", 1, 0), ("radar_mk1", 2, 0),
              ("battery", 3, 0), ("wheels", 4, 0), ("armor_plate", 0, 1),
              ("armor_plate", 1, 1)]
    bp = make_blueprint("bp-war", layout)
    bp.validated = bp.tested = True
    w.blueprints[bp.id] = bp
    district_ids = sorted(w.districts)
    for i in range(n_gangs):
        g = add_gang(w, f" gang-{i}", ["aggressive"], budget=200000,
                     base_district=district_ids[i * (len(district_ids) // max(n_gangs, 1))],
                     gang_id=f"g{i}")
        assign_blueprint(w, g.id, bp.id)
    gang_ids = sorted(w.gangs)
    for j in range(n_mechas):
        owner = gang_ids[j % len(gang_ids)]
        pool = [make_part(d) for d, _, _ in layout]
        m = bp.build(pool, mecha_id=f"m-{new_uid()[:8]}", name=f"War-{j}", owner=owner)
        d = w.districts[w.gangs[owner].base_district]
        m.district = d.id
        m.pos = (d.polygon[0][0] if d.polygon else 0.0, d.polygon[0][1] if d.polygon else 0.0)
        w.mechas[m.id] = m
    return w


def rss_mb() -> float:
    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--districts", type=int, default=60)
    p.add_argument("--gangs", type=int, default=10)
    p.add_argument("--mechas", type=int, default=200)
    p.add_argument("--ticks", type=int, default=600)
    p.add_argument("--dt", type=float, default=1.0)
    args = p.parse_args()

    t0 = time.perf_counter()
    w = build_world(args.districts, args.gangs, args.mechas)
    setup = time.perf_counter() - t0
    alive = len([m for m in w.mechas.values() if not m.destroyed])

    sim = Simulation(w)
    t0 = time.perf_counter()
    for _ in range(args.ticks):
        sim.tick(args.dt)
    elapsed = time.perf_counter() - t0

    print(f"monde           : {args.districts} quartiers, {args.gangs} gangs, "
          f"{alive} mécas actifs au départ")
    print(f"simulation      : {args.ticks} ticks (dt={args.dt}s) "
          f"= {args.ticks * args.dt / 3600.0:.1f} h de temps monde")
    print(f"setup           : {setup:.2f} s")
    print(f"simulation      : {elapsed:.2f} s ({args.ticks / elapsed:.0f} ticks/s, "
          f"{elapsed / args.ticks * 1000:.1f} ms/tick)")
    print(f"mémoire max RSS : {rss_mb():.0f} Mo")
    print(f"batailles       : {len(w.battle_log)}")
    print(f"événements      : {len(w.events)} (journal borné à {500})")
    print(f"mécas détruits  : {len([m for m in w.mechas.values() if m.destroyed])}")
    print(f"territoires     : {sum(len(g.territory) for g in w.gangs.values())} "
          f"quartiers possédés")


if __name__ == "__main__":
    main()
