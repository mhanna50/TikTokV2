"""Collect product photos from the brand's own product page into inbox/<id>/found for choosing."""
from __future__ import annotations

import io
import json
import re
from pathlib import Path
from urllib.parse import urljoin, urlparse

import requests
from PIL import Image

MAX_PHOTOS, MIN_SIDE, MAX_BYTES = 12, 800, 20_000_000
# Never a source: TikTok itself, social sites and marketplaces, where photos may belong to other people.
BLOCKED = ("tiktok.com", "tiktokshop.com", "instagram.com", "facebook.com", "pinterest.com", "youtube.com",
           "amazon.com", "ebay.com", "etsy.com", "temu.com", "aliexpress.com", "walmart.com", "google.com")


def check_page(url: str) -> None:
    parts = urlparse(url)
    host = (parts.hostname or "").lower()
    if parts.scheme != "https" or not host:
        raise ValueError("Use the full https:// address of the brand's own product page.")
    if any(host == b or host.endswith("." + b) for b in BLOCKED):
        raise ValueError(f"{host} is not a brand's own site, so photos are not taken from it.")


def _product_images(node):
    """Images inside Product entries only, so review photos are not picked up."""
    if isinstance(node, list):
        for item in node:
            yield from _product_images(item)
    elif isinstance(node, dict):
        kind = node.get("@type")
        if "Product" in (kind if isinstance(kind, list) else [kind]):
            images = node.get("image") or []
            for image in images if isinstance(images, list) else [images]:
                yield image.get("url") if isinstance(image, dict) else image
        yield from _product_images(node.get("@graph") or [])


def image_urls(html: str, page_url: str) -> list:
    """Photos the page itself declares as the product's official images."""
    found = []
    for block in re.findall(r'<script[^>]+application/ld\+json[^>]*>(.*?)</script>', html, re.S | re.I):
        try:
            found += _product_images(json.loads(block))
        except ValueError:
            continue
    full = [urljoin(page_url, u) for u in found if isinstance(u, str) and u]
    return [u for u in dict.fromkeys(full) if u.startswith("https://")]


def shopify_images(page_url: str) -> list:
    """Many brand shops list every product photo at <product page>.json."""
    parts = urlparse(page_url)
    if "/products/" not in parts.path:
        return []
    r = requests.get(f"https://{parts.netloc}{parts.path.rstrip('/')}.json", timeout=30)
    try:
        return [i["src"] for i in r.json()["product"]["images"]] if r.ok else []
    except (ValueError, KeyError, TypeError):
        return []


def collect(page_url: str, folder: Path) -> list:
    check_page(page_url)
    urls = shopify_images(page_url)
    if not urls:
        page = requests.get(page_url, timeout=30)
        page.raise_for_status()
        check_page(page.url)  # it may have redirected somewhere else
        urls = image_urls(page.text, page.url)
    folder.mkdir(parents=True, exist_ok=True)
    saved, sources = [], [f"Product page: {page_url}"]
    for url in urls[:MAX_PHOTOS]:
        r = requests.get(url, timeout=60)
        if not r.ok or len(r.content) > MAX_BYTES:
            continue
        try:
            img = Image.open(io.BytesIO(r.content))
            img.load()
        except Exception:
            continue
        ext = {"JPEG": "jpg", "PNG": "png", "WEBP": "webp"}.get(img.format)
        if not ext or min(img.size) < MIN_SIDE:
            continue
        path = folder / f"{len(saved) + 1:02d}.{ext}"
        path.write_bytes(r.content)
        saved.append(path)
        sources.append(f"{path.name}: {url}")
    (folder / "sources.txt").write_text("\n".join(sources) + "\n", encoding="utf-8")
    return saved
