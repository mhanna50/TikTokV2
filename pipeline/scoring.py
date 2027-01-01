"""Score, exclude and shortlist. Plain functions with no files or network."""
from __future__ import annotations

import math
import re
from datetime import date

from .products import UNKNOWN


def measures(p: dict, today: date) -> dict:
    """The raw value behind each score part, or 'unknown'."""
    price, rate = p["price"], p["commission_pct"]
    launched = p["launch_date"]
    return {
        "growth": p["growth_pct"],
        "commission": UNKNOWN if UNKNOWN in (price, rate) else price * rate / 100,
        "creators": p["creators"],
        "rating": p["rating"],
        "newness": UNKNOWN if launched == UNKNOWN else max(0, (today - date.fromisoformat(launched)).days),
        "visual": p["visual"],
    }


def score(p: dict, rules: dict, today: date):
    """Returns (total, points per part, list of unknown parts)."""
    points, unknown = {}, []
    for part, value in measures(p, today).items():
        rule = rules[part]
        if value == UNKNOWN:
            unknown.append(part)
            points[part] = 0.0
            continue
        zero, full = rule["zero_at"], rule["full_at"]
        if part == "creators":  # 50 vs 150 matters far more than 1,850 vs 1,950
            value, zero, full = (math.log(max(1, v)) for v in (value, zero, full))
        share = (value - zero) / (full - zero)
        points[part] = round(rule["points"] * min(1, max(0, share)), 1)
    return round(sum(points.values()), 1), points, unknown


def exclusion(p: dict, config: dict):
    """Why a product must be left out, or None."""
    if p["rating"] != UNKNOWN and p["rating"] < config["min_rating"]:
        return f"rated {p['rating']:g}, under {config['min_rating']}"
    name = " " + re.sub(r"[^a-z0-9]+", " ", re.sub(r"['’]", "", p["name"].lower())) + " "
    for reason, words in config["exclude_words"].items():
        for word in words:
            if f" {word} " in name:
                return f"{reason.replace('_', ' ')}: \"{word}\" in the name"
    return None


def shortlist(products: list, config: dict):
    """Best products per brand size. Takes turns between categories and prefers brands not picked yet.
    Never fills a gap with the other size."""
    picks = []
    for size, share in config["brand_mix"].items():
        want = round(config["shortlist_size"] * share)
        pool = sorted((p for p in products if p["brand_size"] == size), key=lambda p: (-p["score"], p["id"]))
        best = []
        while pool and len(best) < want:
            turn = []
            for category in config["categories"]:
                choices = [p for p in pool if p["category"] == category]
                used = {p["brand"] for p in best + turn}
                turn += [p for p in choices if p["brand"] not in used][:1] or choices[:1]
            best += sorted(turn, key=lambda p: -p["score"])
            pool = [p for p in pool if p not in turn]
        picks += sorted(best[:want], key=lambda p: -p["score"])
    return picks
