"""Collect this week's products from Nexscope and turn them into research rows."""
from __future__ import annotations

import json
import re
from datetime import date, timedelta
from pathlib import Path

import requests

from . import brands, scoring
from .nexscope import BudgetReached, CallFailed, Nexscope
from .products import UNKNOWN, BadRow, clean

# Nexscope names categories in Chinese: women's shoes, women's bags, bedding.
CATEGORY_NAMES = {"womens_shoes": "女鞋", "handbags": "女包", "bedding": "床上用品"}
NEW_SEARCHES = {"womens_shoes": "women shoes", "handbags": "handbag", "bedding": "comforter"}
MIN_PRIOR_UNITS = 50  # below this, a growth percentage is just noise
IMAGE_HOSTS = ("volces.com", "linkfox.com")  # Nexscope's own copies, never TikTok's servers


def number(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def day(value):
    """20260712 -> 2026-07-12"""
    text = str(value or "")
    return f"{text[:4]}-{text[4:6]}-{text[6:]}" if re.fullmatch(r"\d{8}", text) else ""


def growth(item: dict):
    """Last 30 days against the 30 days before. Blank when that comparison would mislead."""
    last, both = number(item.get("totalSale30dCnt")), number(item.get("totalSale60dCnt"))
    first, seen = day(item.get("firstCrawlDt")), day(item.get("lastCrawlDt"))
    if last is None or both is None or both - last < MIN_PRIOR_UNITS:
        return ""
    if first and seen and (date.fromisoformat(seen) - date.fromisoformat(first)).days < 60:
        return ""  # on sale for only part of the earlier period
    return round((last / (both - last) - 1) * 100, 1)


def category(item: dict):
    name = str(item.get("categoryName") or "")
    ours = next((ours for ours, theirs in CATEGORY_NAMES.items() if theirs in name), None)
    title = re.sub(r"['’]", "", str(item.get("title") or "").lower())
    if ours == "womens_shoes" and re.search(r"\bmens?\b", title) and not re.search(r"\bwom[ae]ns?\b", title):
        return None  # sometimes filed under women's by mistake
    return ours


def images(item: dict) -> list:
    """Listing photos, in listing order."""
    value = item.get("productImageUrls") or item.get("coverUrl") or []
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except ValueError:
            return []
    if value and isinstance(value[0], dict):
        value = [v.get("url") for v in sorted(value, key=lambda v: v.get("index", 0))]
    return [u for u in value if isinstance(u, str) and u.startswith("https://")]


def to_row(item: dict, brand: str) -> dict:
    """One research row. Zero means 'not available' for rating and commission, so it becomes blank."""
    return {
        "name": item.get("title"), "brand": brand, "category": category(item),
        "link": f"https://shop.tiktok.com/view/product/{item['productId']}",
        "launch_date": day(item.get("firstCrawlDt")), "price": item.get("minPrice"),
        "units_sold": item.get("totalSale30dCnt"), "growth_pct": growth(item),
        "rating": number(item.get("productRating")) or "",
        "commission_pct": round((number(item.get("productCommissionRate")) or 0) * 100, 2) or "",
        "creators": item.get("totalIflCnt"), "data_date": day(item.get("lastCrawlDt")),
        "sources": "Nexscope; units and growth are the last 30 days", "images": images(item),
    }


def named(brand: str, title) -> bool:
    return brands.key(brand) in brands.key(str(title or ""))


def add_brand_rows(client: Nexscope, brand_data, rules, rows, notes) -> None:
    """Adds to rows as it goes, so nothing is lost if the run stops early."""
    for brand in brand_data["brands"]:
        if brand["status"] == "paused":
            continue
        try:
            found = client.call("tiktok-product-search", {
                "keyword": str(brand["name"]), "region": "US", "minTotalSale30dCnt": rules["min_units_30d"],
                "productSortField": 5, "sortType": 1, "pageNum": 1, "pageSize": rules["rows_per_brand"]})
        except CallFailed as e:
            notes.append(f"{brand['name']} could not be checked: {e}")
            continue
        keep = [to_row(i, str(brand["name"])) for i in found if category(i) and named(brand["name"], i.get("title"))]
        if not keep:
            notes.append(f"{brand['name']}: no matching product sold {rules['min_units_30d']}+ in 30 days")
        rows += keep


def shop_of(client: Nexscope, product_ids: list) -> dict:
    """Shop details for each product id. One product lookup, then one lookup per shop."""
    if not product_ids:
        return {}
    shops, out = {}, {}
    for item in client.call("tiktok-batch-product-detail", {"productIds": sorted(product_ids)}):
        seller = str(item.get("sellerId") or "")
        if seller and seller not in shops:
            found = client.call("tiktok-seller-detail", {"sellerId": seller})
            shops[seller] = found[0] if found else {}
        out[str(item["productId"])] = {**shops.get(seller, {}), "_images": images(item)}
    return out


def new_brand_rows(client: Nexscope, brand_data, config, today: date, notes) -> list:
    """Newer products from shops that are not in brands.yaml yet. The shop name is used as the brand."""
    rules, picked = config["research"], []
    for ours in config["categories"]:
        try:
            found = client.call("tiktok-product-search", {
                "keyword": NEW_SEARCHES[ours], "region": "US", "minTotalSale30dCnt": rules["min_units_30d"],
                "minProductRating": config["min_rating"], "productSortField": 5, "sortType": 1,
                "minFirstCrawlDt": int((today - timedelta(days=rules["new_within_days"])).strftime("%Y%m%d")),
                "pageNum": 1, "pageSize": rules["rows_per_category"]})
        except CallFailed as e:
            notes.append(f"New {ours} brands could not be checked: {e}")
            continue
        fresh = [to_row(i, "new") for i in found if category(i) == ours
                 and not any(named(b["name"], i.get("title")) for b in brand_data["brands"])]
        picked += best(fresh, config, today)[:2]
    shops = shop_of(client, [r["link"].rsplit("/", 1)[1] for r in picked])
    rows = []
    for row in picked:
        shop = shops.get(row["link"].rsplit("/", 1)[1], {})
        name, total = shop.get("sellerName") or shop.get("shopName"), number(shop.get("totalSaleCnt"))
        if name:
            size = "" if total is None else "big" if total >= rules["big_brand_units"] else "small"
            rows.append({**row, "brand": name, "shop": name, "brand_size": size})
    return rows


def best(rows, config, today) -> list:
    """Rows that pass the exclusion rules, best score first."""
    scored = []
    for row in rows:
        try:
            product = clean(row, config["categories"])
        except BadRow:
            continue
        if not scoring.exclusion(product, config):
            scored.append((scoring.score(product, config["scoring"], today)[0], row))
    return [row for _, row in sorted(scored, key=lambda s: -s[0])]


def gather(client: Nexscope, brand_data, config, today: date):
    """Returns (rows, notes). Stops cleanly at the spending limit and keeps what it has."""
    rows, notes = [], []
    try:
        add_brand_rows(client, brand_data, config["research"], rows, notes)
        rows += new_brand_rows(client, brand_data, config, today, notes)
    except (BudgetReached, CallFailed) as e:
        notes.append(f"Research is incomplete: {e}")
    return rows, notes


def add_details(client: Nexscope, picks: list, inbox: Path) -> list:
    """Shop names and listing photos for the shortlist. Returns notes."""
    notes = []
    wanted = [p for p in picks if re.fullmatch(r"\d+", p["id"])]
    try:
        shops = shop_of(client, [p["id"] for p in wanted])
    except (BudgetReached, CallFailed) as e:
        shops = {}
        notes.append(f"Shop names are missing: {e}")
    for p in wanted:
        shop = shops.get(p["id"], {})
        if p["shop"] == UNKNOWN:
            p["shop"] = shop.get("sellerName") or shop.get("shopName") or UNKNOWN
        urls = shop.get("_images") or p["images"]
        saved = save_photos(urls, inbox / p["id"] / "found")
        if not saved:
            notes.append(f"{p['name'][:50]}: no listing photos could be saved")
    return notes


def save_photos(urls: list, folder: Path) -> int:
    """Save listing photos for choosing. Using them still needs the brand's permission."""
    folder.mkdir(parents=True, exist_ok=True)
    count = 0
    for n, url in enumerate(urls[:12], 1):
        host = (requests.utils.urlparse(url).hostname or "").lower()
        if not any(host == h or host.endswith("." + h) for h in IMAGE_HOSTS):
            continue
        ext = "webp" if ".webp" in url else "jpg"
        path = folder / f"{n:02d}.{ext}"
        if not path.exists():
            try:
                r = requests.get(url, timeout=30)
            except requests.RequestException:
                continue
            if not r.ok:
                continue
            path.write_bytes(r.content)
        count += 1
    return count
