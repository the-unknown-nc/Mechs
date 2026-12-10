"""Reproductibilité de la génération : même seed => mêmes données, partout."""

from __future__ import annotations

from mechs.world.districts import generate_districts
from mechs.world.terrain import TerrainGenerator, encode_terrain
from mechs.world.seed import stable_seed


def test_stable_seed_is_deterministic():
    assert stable_seed("abc", 1, 2.5) == stable_seed("abc", 1, 2.5)
    assert stable_seed("abc", 1) != stable_seed("abc", 2)


def test_terrain_deterministic_across_generators():
    gen_a = TerrainGenerator("seed-commune", 256)
    gen_b = TerrainGenerator("seed-commune", 256)
    chunk_a = encode_terrain(gen_a.generate_chunk(3, -7))
    chunk_b = encode_terrain(gen_b.generate_chunk(3, -7))
    assert chunk_a == chunk_b
    assert len(chunk_a) == 64 * 64


def test_terrain_differs_between_seeds():
    gen_a = TerrainGenerator("seed-a", 256)
    gen_b = TerrainGenerator("seed-b", 256)
    assert encode_terrain(gen_a.generate_chunk(0, 0)) != encode_terrain(gen_b.generate_chunk(0, 0))


def test_terrain_contains_several_biomes():
    gen = TerrainGenerator("seed-biomes", 256)
    grid = gen.generate_chunk(0, 0)
    flat = {t for row in grid for t in row}
    assert len(flat) >= 2


def test_districts_deterministic_and_irregular():
    d1 = generate_districts("seed-commune")
    d2 = generate_districts("seed-commune")
    assert [d.name for d in d1] == [d.name for d in d2]
    assert len(d1) >= 12
    for district in d1:
        assert len(district.polygon) >= 3
        assert district.area > 0
        assert district.district_type
    areas = [round(d.area) for d in d1]
    assert len(set(areas)) > 1, "Les quartiers doivent être de formes/tailles variées"


def test_district_types_include_no_economy_features():
    types = {d.district_type for d in generate_districts("seed-commune")}
    allowed = {"residential", "industrial", "commercial_decor", "military_abandoned", "wasteland", "recovery_zone"}
    assert types <= allowed
    assert all("market" not in t and "shop" not in t for t in types)
