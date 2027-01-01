import io
from types import SimpleNamespace

import pytest
from PIL import Image

from pipeline import photos


@pytest.mark.parametrize("url", ["https://shop.tiktok.com/x", "https://www.amazon.com/x", "http://brand.com/x", "brand.com"])
def test_refuses_other_peoples_sites(url):
    with pytest.raises(ValueError):
        photos.check_page(url)


def test_only_the_products_own_images_are_used():
    html = '''<img src="/banner.jpg"><script type="application/ld+json">{"@graph":[{"@type":"Product",
      "image":["/a.jpg","https://cdn.x/b.jpg","/a.jpg"],"review":{"@type":"Review","image":"https://cdn.x/customer.jpg"}}]}</script>'''
    assert photos.image_urls(html, "https://brand.com/p") == ["https://brand.com/a.jpg", "https://cdn.x/b.jpg"]


def test_collect_skips_small_photos_and_records_sources(tmp_path, monkeypatch):
    def jpg(side):
        buf = io.BytesIO()
        Image.new("RGB", (side, side)).save(buf, "JPEG")
        return buf.getvalue()
    monkeypatch.setattr(photos, "shopify_images", lambda url: ["https://c/big", "https://c/small", "https://c/bad"])
    bodies = {"https://c/big": jpg(900), "https://c/small": jpg(300), "https://c/bad": b"nope"}
    monkeypatch.setattr(photos.requests, "get", lambda u, timeout: SimpleNamespace(ok=True, content=bodies[u]))
    saved = photos.collect("https://brand.com/products/x", tmp_path / "found")
    assert [p.name for p in saved] == ["01.jpg"]
    assert "https://c/big" in (tmp_path / "found/sources.txt").read_text()
