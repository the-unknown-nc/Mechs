"""API HTTP : santé, mondes, quartiers, chunks, sauvegardes, sandbox."""

from __future__ import annotations


async def test_health(client):
    response = await client.get("/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


async def test_world_lifecycle(client):
    created = await client.post("/worlds", json={"name": "Alpha", "seed": "s1"})
    assert created.status_code == 201
    world = created.json()
    assert world["seed"] == "s1"

    duplicate = await client.post("/worlds", json={"name": "Alpha"})
    assert duplicate.status_code == 409
    assert duplicate.json()["error"]["code"] == "conflict"

    fetched = await client.get(f"/worlds/{world['id']}")
    assert fetched.status_code == 200
    assert fetched.json()["name"] == "Alpha"

    listed = await client.get("/worlds")
    assert len(listed.json()) == 1

    deleted = await client.delete(f"/worlds/{world['id']}")
    assert deleted.status_code == 204
    missing = await client.get(f"/worlds/{world['id']}")
    assert missing.status_code == 404


async def test_districts_endpoint(client, world):
    response = await client.get(f"/worlds/{world['id']}/districts")
    assert response.status_code == 200
    districts = response.json()
    assert len(districts) >= 12
    sample = districts[0]
    assert {"name", "district_type", "polygon", "center", "area"} <= set(sample)
    assert len(sample["polygon"]) >= 3


async def test_chunk_get_and_tile_edit_flow(client, world):
    get_chunk = await client.get(f"/worlds/{world['id']}/chunks/0/0")
    assert get_chunk.status_code == 200
    body = get_chunk.json()
    assert body["size"] == 64
    assert len(body["terrain"]) == 64 * 64

    edited = await client.put(
        f"/worlds/{world['id']}/chunks/0/0/tiles", json={"tiles": [[1, 1, 4], [2, 2, 4]]}
    )
    assert edited.status_code == 200
    assert edited.json()["tiles_applied"] == 2

    flushed = await client.post(f"/worlds/{world['id']}/flush")
    assert flushed.json()["chunks_written"] == 1

    reloaded = await client.get(f"/worlds/{world['id']}/chunks/0/0")
    terrain = reloaded.json()["terrain"]
    chars = body["terrain_chars"]
    assert terrain[64 + 1] == chars[4]
    assert terrain[2 * 64 + 2] == chars[4]

    mods = await client.get(f"/worlds/{world['id']}/modifications")
    assert any(m["kind"] == "terrain_tiles" for m in mods.json())


async def test_chunk_out_of_bounds(client, world):
    response = await client.get(f"/worlds/{world['id']}/chunks/9999/9999")
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"


async def test_snapshot_create_list_restore(client, world):
    get_before = await client.get(f"/worlds/{world['id']}/chunks/0/0")
    chars = get_before.json()["terrain_chars"]
    natural = get_before.json()["terrain"][4 * 64 + 4]
    natural_index = chars.index(natural)
    edit_index = (natural_index + 1) % len(chars)

    await client.put(
        f"/worlds/{world['id']}/chunks/0/0/tiles", json={"tiles": [[3, 3, 0], [4, 4, edit_index]]}
    )

    created = await client.post(f"/worlds/{world['id']}/snapshots", json={"label": "avant-test"})
    assert created.status_code == 201

    listed = await client.get(f"/worlds/{world['id']}/snapshots")
    assert len(listed.json()) == 1

    more = await client.put(f"/worlds/{world['id']}/chunks/0/0/tiles", json={"tiles": [[4, 4, 0]]})
    assert more.status_code == 200

    snapshot_id = created.json()["id"]
    restored = await client.post(f"/worlds/{world['id']}/snapshots/{snapshot_id}/restore")
    assert restored.status_code == 200
    assert restored.json()["restored_chunks"] == 1

    state = await client.get(f"/worlds/{world['id']}/chunks/0/0")
    assert state.json()["terrain"][3 * 64 + 3] == chars[0]
    assert (
        state.json()["terrain"][4 * 64 + 4] == chars[edit_index]
    ), "La restauration doit ramener l'état du snapshot"


async def test_sandbox_settings_roundtrip(client):
    initial = await client.get("/sandbox/settings")
    assert initial.status_code == 200
    assert initial.json()["gravity"] > 0

    updated = await client.patch("/sandbox/settings", json={"gravity": 3.72})
    assert updated.json()["gravity"] == 3.72
    restored = await client.patch("/sandbox/settings", json={"gravity": 9.81})
    assert restored.json()["gravity"] == 9.81


async def test_unknown_world_returns_404(client):
    response = await client.get("/worlds/inconnu")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "not_found"
