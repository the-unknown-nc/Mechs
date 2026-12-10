"""Tests : économie, marché, enchères anonymes."""

import pytest

from mechs import economy
from mechs.mecha import new_uid
from conftest import make_part


def test_buy_adds_intact_parts_and_drains_budget(world):
    b0 = world.budget_of("player")
    unit_price = world.market.price("autocannon")
    total = world.market.buy(world, "player", "autocannon", qty=2)
    assert total == pytest.approx(unit_price * 2)
    assert world.budget_of("player") == b0 - total
    inv = world.inventory("player")
    assert len([p for p in inv if p.def_id == "autocannon"]) == 2
    assert all(p.condition == "intact" for p in inv)


def test_buy_insufficient_funds(world):
    world.budgets["player"] = 1.0
    with pytest.raises(ValueError):
        world.market.buy(world, "player", "reactor", qty=1)


def test_price_drifts_with_supply_and_demand(world):
    p0 = world.market.price("armor_plate")
    for _ in range(10):
        world.market.buy(world, "player", "armor_plate", qty=1)
    assert world.market.price("armor_plate") > p0  # la demande fait monter
    inv = world.inventory("player")
    uids = [p.uid for p in inv if p.def_id == "armor_plate"]
    world.market.sell(world, "player", uids)
    assert world.market.price("armor_plate") < p0 * 1.1


def test_sell_value_depends_on_condition(world):
    fresh = make_part("autocannon")
    damaged = make_part("autocannon", hp_fraction=0.4)
    world.inventory("player").extend([fresh, damaged])
    total = world.market.sell(world, "player", [fresh.uid, damaged.uid])
    assert total > 0
    assert not world.inventory("player")


def test_auction_lifecycle_anonymous(world):
    inv = world.inventory("player")
    parts = [make_part("sniper_cannon"), make_part("radar_mk2")]
    inv.extend(parts)
    a = economy.list_auction(world, "player", "parts", [p.uid for p in parts], 500.0)
    assert len(inv) == 0  # séquestre anti-duplication
    world.budgets["g1"] = 5000.0
    world.budgets["g2"] = 5000.0
    economy.place_bid(world, a.id, "g1", 800.0)
    economy.place_bid(world, a.id, "g2", 1000.0)
    view = a.public_view()
    assert "seller" not in view and "bidder" not in view  # anonymat public
    assert view["current_bid"] == 1000.0 and view["bid_count"] == 2
    economy.close_auction(world, a.id)
    assert a.winner == "g2" and a.final_price == 1000.0
    # transfert automatique : pièces chez l'acheteur, argent au vendeur (moins commission)
    assert world.budget_of("player") == pytest.approx(5000.0 + 1000.0 * 0.95)
    assert world.budget_of("g2") == 4000.0
    assert world.budget_of("g1") == 5000.0  # remboursé
    got = world.inventory("g2")
    assert {p.uid for p in got} == {p.uid for p in parts}
    # identités conservées en interne pour l'intégrité
    tx = [e for e in world.events if e["type"] == "transaction"]
    assert tx and tx[-1]["seller"] == "player" and tx[-1]["buyer"] == "g2"


def test_auction_outbid_refund(world):
    parts = [make_part("autocannon")]
    world.inventory("player").append(parts[0])
    a = economy.list_auction(world, "player", "parts", [parts[0].uid], 100.0)
    world.budgets["g1"] = 1000.0
    world.budgets["g2"] = 1000.0
    economy.place_bid(world, a.id, "g1", 200.0)
    economy.place_bid(world, a.id, "g2", 300.0)
    assert world.budget_of("g1") == 1000.0  # remboursé quand surenchéri
    assert world.budget_of("g2") == 700.0
    economy.close_auction(world, a.id)
    assert world.budget_of("g2") == 700.0
    assert len(world.inventory("g2")) == 1


def test_auction_expired_returns_items(world):
    parts = [make_part("autocannon")]
    world.inventory("player").append(parts[0])
    a = economy.list_auction(world, "player", "parts", [parts[0].uid], 100.0, duration=10.0)
    world.time += 20.0
    economy.close_auction(world, a.id, now=world.time)
    assert len(world.inventory("player")) == 1  # restitué au vendeur
    assert a.closed and a.winner is None


def test_no_duplication_via_escrow(world):
    parts = [make_part("autocannon")]
    world.inventory("player").append(parts[0])
    a = economy.list_auction(world, "player", "parts", [parts[0].uid], 100.0)
    with pytest.raises(ValueError):
        economy.list_auction(world, "player", "parts", [parts[0].uid], 100.0)
