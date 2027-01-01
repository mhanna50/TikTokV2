"""Keep the brand list up to date. Your notes are never touched."""
from __future__ import annotations

import re

from .products import UNKNOWN


def key(name: str) -> str:
    return re.sub(r"[^a-z0-9]", "", name.lower())


def find(data, name: str):
    return next((b for b in data["brands"] if key(b["name"]) == key(name)), None)


def log(brand, today, text: str) -> None:
    brand.setdefault("history", []).append(f"{today}: {text}")


def add_new(data, products, limit: int, today):
    """Add unseen brands as unverified. Returns (added names, names over the limit or missing a size)."""
    added, skipped = [], {}
    for p in products:
        if find(data, p["brand"]):
            continue
        if p["brand_size"] == UNKNOWN:
            skipped[p["brand"]] = "tell me if it is a big or small brand"
        elif len(added) >= limit:
            skipped[p["brand"]] = f"over the limit of {limit} new brands per run"
        else:
            brand = {"name": p["brand"], "category": p["category"], "size": p["brand_size"],
                     "status": "unverified", "notes": "", "history": []}
            log(brand, today, "added as unverified; first seen in research")
            data["brands"].append(brand)
            added.append(p["brand"])
    return added, skipped


def pause_falling(data, products, minimum: int, today):
    """Pause brands whose every product with known growth is falling."""
    paused = []
    for brand in data["brands"]:
        growth = [p["growth_pct"] for p in products
                  if key(p["brand"]) == key(brand["name"]) and p["growth_pct"] != UNKNOWN]
        if brand["status"] != "paused" and len(growth) >= minimum and max(growth) < 0:
            brand["status"] = "paused"
            log(brand, today, f"paused; sales falling on all {len(growth)} products with known growth")
            paused.append(brand["name"])
    return paused
