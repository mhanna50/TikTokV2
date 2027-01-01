"""Turn pasted rows into clean product records. Missing stays 'unknown'; nothing is estimated."""
from __future__ import annotations

import csv
import hashlib
import json
import re
from datetime import date
from pathlib import Path

UNKNOWN = "unknown"
COLUMNS = [
    "name", "brand", "brand_size", "category", "link", "shop", "launch_date", "price",
    "units_sold", "growth_pct", "rating", "commission_pct", "creators", "visual", "data_date", "sources",
]
NUMBERS = ("price", "units_sold", "growth_pct", "rating", "commission_pct", "creators", "visual")
DATES = ("launch_date", "data_date")
BLANK = {"", "unknown", "n/a", "na", "-", "--", "none", "null"}
LIMITS = {"rating": (0, 5), "commission_pct": (0, 100), "visual": (0, 10),
          "price": (0, None), "units_sold": (0, None), "creators": (0, None)}


class BadRow(ValueError):
    pass


def parse_number(text):
    """'$24.99' -> 24.99, '1.2k' -> 1200, '35%' -> 35. A range uses its lower end."""
    text = str(text if text is not None else "").strip().lower()
    if text in BLANK:
        return UNKNOWN
    text = re.sub(r"[$,%+\s]", "", text)
    text = re.split(r"(?<=[\dkm])[-–]", text)[0]
    match = re.fullmatch(r"(-?\d*\.?\d+)([km]?)", text)
    if not match:
        raise BadRow(f"can't read the number '{text}'")
    return float(match[1]) * {"": 1, "k": 1_000, "m": 1_000_000}[match[2]]


def product_id(name: str, brand: str, link: str) -> str:
    """Use TikTok's own number from the link when there is one; otherwise build a stable id."""
    match = re.search(r"\d{12,}", link)
    if match:
        return match[0]
    slug = re.sub(r"[^a-z0-9]+", "-", f"{brand} {name}".lower()).strip("-")[:40].strip("-")
    return f"{slug}-{hashlib.sha1(f'{brand}|{name}'.lower().encode()).hexdigest()[:6]}"


def clean(row: dict, categories) -> dict:
    row = {str(k).strip().lower(): v for k, v in row.items() if k}
    out = {}
    for col in COLUMNS:
        value = row.get(col)
        if col in NUMBERS:
            try:
                value = parse_number(value)
            except BadRow as e:
                raise BadRow(f"{col}: {e}")
            low, high = LIMITS.get(col, (None, None))
            if value != UNKNOWN and ((low is not None and value < low) or (high is not None and value > high)):
                raise BadRow(f"{col}: {value:g} is out of range")
        else:
            value = str(value if value is not None else "").strip()
            value = UNKNOWN if value.lower() in BLANK else value
        if col in DATES and value != UNKNOWN:
            try:
                date.fromisoformat(value)
            except ValueError:
                raise BadRow(f"{col}: write dates as YYYY-MM-DD, not '{value}'")
        out[col] = value
    for col in ("name", "brand"):
        if out[col] == UNKNOWN:
            raise BadRow(f"{col} is missing")
    if out["category"] not in categories:
        raise BadRow(f"category must be one of: {', '.join(categories)}")
    if out["brand_size"] not in ("big", "small", UNKNOWN):
        raise BadRow("brand_size must be big or small")
    out["id"] = product_id(out["name"], out["brand"], out["link"])
    return out


def read_file(path: Path) -> list:
    text = path.read_text(encoding="utf-8-sig")
    if path.suffix.lower() == ".json":
        return json.loads(text)
    return list(csv.DictReader(text.splitlines()))


def clean_rows(rows: list, categories):
    """Returns (products, problems)."""
    products, problems = {}, []
    for i, row in enumerate(rows, 1):
        try:
            product = clean(row, categories)
        except BadRow as e:
            problems.append(f"Row {i} ({row.get('name') or 'no name'}): {e}")
            continue
        if product["id"] in products:
            problems.append(f"Row {i} ({product['name']}): same product appears twice; used the first")
            continue
        product["images"] = row.get("images") or []
        products[product["id"]] = product
    return list(products.values()), problems
