"""Économie : marché automatisé, budgets, enchères anonymes.

Le marché suit l'offre et la demande par indice de prix par catégorie.
Les enchères sont anonymes côté public ; le serveur conserve les identités
internes (registre des transactions) pour l'intégrité.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field

from . import catalog as cat
from . import config as cfg
from .mecha import PartInstance


def _escrow_parts(world, part_uids: list[str], from_owner: str) -> list[dict]:
    """Retire les pièces de l'inventaire du vendeur et les séquestre (anti-duplication)."""
    inv = world.inventory(from_owner)
    escrow = []
    for uid in part_uids:
        part = next((p for p in inv if p.uid == uid), None)
        if part is None:
            raise ValueError(f"pièce absente de l'inventaire : {uid}")
        inv.remove(part)
        escrow.append(part.to_dict())
    return escrow


def _release_escrow(world, escrow: list[dict], owner: str) -> None:
    inv = world.inventory(owner)
    for pd in escrow:
        inv.append(PartInstance.from_dict(pd))


# ---------------------------------------------------------------- Marché
@dataclass
class Market:
    indexes: dict = field(default_factory=dict)  # catégorie -> indice de prix

    def _index(self, category: str) -> float:
        return self.indexes.get(category, 1.0)

    def price(self, def_id: str) -> float:
        d = cat.get(def_id)
        return round(d.price * self._index(d.category), 2)

    def buy(self, world, buyer: str, def_id: str, qty: int = 1) -> float:
        """Achat de pièces neuves (état intact) au prix courant."""
        total = self.price(def_id) * qty
        if not world.pay(buyer, total):
            raise ValueError(f"fonds insuffisants pour {buyer} ({total} requis)")
        inv = world.inventory(buyer)
        for _ in range(qty):
            from .mecha import new_uid
            d = cat.get(def_id)
            inv.append(PartInstance(uid=new_uid(), def_id=def_id, hp=d.hp))
        self._bump(d.category, +cfg.MARKET_DRIFT)
        world.append_event("market_buy", buyer=buyer, def_id=def_id, qty=qty, total=total)
        return total

    def sell(self, world, seller: str, part_uids: list[str]) -> float:
        """Vente de pièces d'occasion : la valeur dépend de leur état réel."""
        inv = world.inventory(seller)
        total = 0.0
        sold = []
        for uid in part_uids:
            part = next((p for p in inv if p.uid == uid), None)
            if part is None or part.mounted_on is not None:
                continue
            value = round(self.price(part.def_id) * (0.3 + 0.7 * part.hp_fraction) * 0.8, 2)
            total += value
            sold.append(part)
        for part in sold:
            inv.remove(part)
            self._bump(part.d.category, -cfg.MARKET_DRIFT)
        world.earn(seller, total)
        if sold:
            world.append_event("market_sell", seller=seller, count=len(sold), total=total)
        return total

    def _bump(self, category: str, delta: float) -> None:
        cur = self._index(category) + delta
        self.indexes[category] = min(cfg.MARKET_INDEX_MAX, max(cfg.MARKET_INDEX_MIN, cur))

    def tick(self) -> None:
        for k in list(self.indexes):
            cur = self.indexes[k]
            self.indexes[k] = cur + (1.0 - cur) * cfg.MARKET_DECAY

    def to_dict(self) -> dict:
        return {"indexes": dict(self.indexes)}

    @classmethod
    def from_dict(cls, d: dict) -> "Market":
        return cls(indexes=dict(d.get("indexes", {})))


# ---------------------------------------------------------------- Enchères
@dataclass
class Auction:
    id: str
    seller: str
    kind: str                     # "parts" ou "mecha"
    item_ids: list[str]           # uids de pièces, ou [mecha_id]
    escrow: list = field(default_factory=list)  # pièces séquestrées (sérialisées)
    start_price: float = 0.0
    ends_at: float = 0.0
    bids: list = field(default_factory=list)    # [{"bidder", "amount", "time"}]
    closed: bool = False
    winner: str | None = None
    final_price: float | None = None

    @property
    def current_bid(self) -> float:
        return self.bids[-1]["amount"] if self.bids else self.start_price

    def public_view(self) -> dict:
        """Vue publique : vendeur et enchérisseurs anonymes."""
        return {
            "id": self.id, "kind": self.kind, "start_price": self.start_price,
            "current_bid": self.current_bid, "ends_at": self.ends_at,
            "closed": self.closed, "bid_count": len(self.bids),
        }

    def to_dict(self) -> dict:
        return {"id": self.id, "seller": self.seller, "kind": self.kind,
                "item_ids": list(self.item_ids), "escrow": [dict(e) for e in self.escrow],
                "start_price": self.start_price, "ends_at": self.ends_at,
                "bids": [dict(b) for b in self.bids], "closed": self.closed,
                "winner": self.winner, "final_price": self.final_price}

    @classmethod
    def from_dict(cls, d: dict) -> "Auction":
        return cls(id=d["id"], seller=d["seller"], kind=d["kind"], item_ids=list(d["item_ids"]),
                   escrow=[dict(e) for e in d.get("escrow", [])], start_price=d["start_price"],
                   ends_at=d["ends_at"], bids=[dict(b) for b in d.get("bids", [])],
                   closed=d.get("closed", False), winner=d.get("winner"),
                   final_price=d.get("final_price"))


def list_auction(world, seller: str, kind: str, item_ids: list[str], start_price: float,
                 duration: float = 300.0) -> Auction:
    if kind == "parts":
        escrow = _escrow_parts(world, item_ids, seller)
    elif kind == "mecha":
        m = world.mechas.get(item_ids[0])
        if m is None or m.owner != seller or m.destroyed or m.escrowed:
            raise ValueError("méca introuvable ou non vendable")
        m.escrowed = True
        escrow = []
    else:
        raise ValueError(f"type d'enchère inconnu : {kind}")
    a = Auction(id=uuid.uuid4().hex[:10], seller=seller, kind=kind, item_ids=list(item_ids),
                escrow=escrow, start_price=start_price, ends_at=world.time + duration)
    world.auctions[a.id] = a
    world.append_event("auction_listed", auction=a.id, kind=kind)
    return a


def place_bid(world, auction_id: str, bidder: str, amount: float) -> None:
    a = world.auctions[auction_id]
    if a.closed or world.time >= a.ends_at:
        raise ValueError("enchère terminée")
    if amount <= a.current_bid:
        raise ValueError("enchère trop basse")
    if not world.pay(bidder, amount):
        raise ValueError("fonds insuffisants")
    if a.bids:
        world.earn(a.bids[-1]["bidder"], a.bids[-1]["amount"])  # remboursement du précédent
    a.bids.append({"bidder": bidder, "amount": amount, "time": world.time})
    world.append_event("auction_bid", auction=a.id, amount=amount)


def close_auction(world, auction_id: str, now: float | None = None) -> None:
    a = world.auctions[auction_id]
    if a.closed:
        return
    if now is not None and now < a.ends_at and a.bids:
        return  # clôture anticipée interdite tant qu'il y a des enchères
    a.closed = True
    if a.bids:
        winner = a.bids[-1]["bidder"]
        price = a.bids[-1]["amount"]
        proceeds = round(price * (1.0 - cfg.AUCTION_FEE), 2)
        a.winner, a.final_price = winner, price
        world.earn(a.seller, proceeds)
        if a.kind == "parts":
            inv = world.inventory(winner)
            for pd in a.escrow:
                inv.append(PartInstance.from_dict(pd))
            a.escrow = []
        else:
            m = world.mechas[a.item_ids[0]]
            m.owner = winner
            m.escrowed = False
        world.append_event("auction_sold", auction=a.id, price=price, proceeds=proceeds)
        world.battle_log  # no-op, garde la liste vivante
        world.append_event("transaction", kind="auction", auction=a.id,
                           seller=a.seller, buyer=winner, amount=price)
    else:
        if a.kind == "parts":
            _release_escrow(world, a.escrow, a.seller)
            a.escrow = []
        else:
            m = world.mechas[a.item_ids[0]]
            m.escrowed = False
        world.append_event("auction_expired", auction=a.id)
