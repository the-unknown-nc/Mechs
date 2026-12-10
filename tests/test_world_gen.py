"""Tests : génération de monde seedée, quartiers polygonaux, connexité."""

from mechs.world import generate_districts, _point_in_poly


def test_same_seed_same_map():
    d1, r1 = generate_districts(seed=1234, n_districts=12)
    d2, r2 = generate_districts(seed=1234, n_districts=12)
    assert sorted(d1) == sorted(d2)
    for k in d1:
        assert d1[k].name == d2[k].name
        assert d1[k].terrain == d2[k].terrain
        assert d1[k].polygon == d2[k].polygon
        assert sorted(d1[k].neighbors) == sorted(d2[k].neighbors)
        assert d1[k].resources == d2[k].resources
    assert r1 == r2


def test_different_seed_different_map():
    d1, _ = generate_districts(seed=1, n_districts=12)
    d2, _ = generate_districts(seed=2, n_districts=12)
    names1 = sorted(d.name for d in d1.values())
    names2 = sorted(d.name for d in d2.values())
    assert names1 != names2


def test_districts_have_polygon_and_neighbors():
    d, roads = generate_districts(seed=7, n_districts=12)
    assert len(d) == 12
    for district in d.values():
        assert len(district.polygon) >= 3
        assert district.terrain in ("desert", "plains", "mountains", "rocky",
                                    "ruins", "industrial", "military", "commercial")
        assert "scrap" in district.resources
        assert len(district.neighbors) >= 1
    # connexité : parcours depuis un quartier atteint tout le monde
    start = next(iter(d))
    seen = {start}
    stack = [start]
    while stack:
        cur = stack.pop()
        for n in d[cur].neighbors:
            if n not in seen:
                seen.add(n)
                stack.append(n)
    assert len(seen) == len(d)
    # routes = arêtes symétriques
    for a, b in roads:
        assert b in d[a].neighbors and a in d[b].neighbors


def test_polygons_partition_space():
    d, _ = generate_districts(seed=99, n_districts=9, width=900.0, height=900.0)
    for district in d.values():
        cx = sum(p[0] for p in district.polygon) / len(district.polygon)
        cy = sum(p[1] for p in district.polygon) / len(district.polygon)
        assert 0 <= cx <= 900 and 0 <= cy <= 900
