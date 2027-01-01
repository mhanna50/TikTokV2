import pytest
from PIL import Image

from pipeline import claims, edit, files, layouts, placeholder

CONFIG = files.load_yaml("config.yaml")
LISTING = "Crocs Classic Clog\nSoft foam footbed, $49.99\n100% cotton sheet set\nWaterproof upper material\nBest gift for her\n"


# --- layouts

def test_at_least_eight_layouts_that_follow_the_rules():
    assert len(layouts.LAYOUTS) >= 8
    assert {n: layouts.problems(l, CONFIG) for n, l in layouts.LAYOUTS.items()} == {n: [] for n in layouts.LAYOUTS}


def test_rule_check_catches_bad_placement():
    bad = dict(photos=[(.05, .02), (.70, .40)], text=(.05, .75, .79, .09), product=(.04, .34, .92, .35))
    text = " ".join(layouts.problems(bad, CONFIG))
    assert "photo 1 is outside" in text and "photo 2 covers the product" in text and "text is outside" in text


def test_layouts_rotate_without_back_to_back():
    used = []
    for _ in range(25):
        used.append(layouts.choose(used, CONFIG))
    assert all(a != b for a, b in zip(used, used[1:]))
    assert set(used) == set(layouts.LAYOUTS)


# --- on-screen text

@pytest.mark.parametrize("text", ["Soft foam footbed", "100% cotton sheet set", "crocs classic CLOG"])
def test_listing_wording_is_accepted(text):
    assert claims.problems(text, LISTING, CONFIG) == []


@pytest.mark.parametrize("text,why", [
    ("Soft foam", "3 to 6"), ("Soft leather footbed", "not in listing"), ("footbed, $49.99 100% cotton", "Prices"),
    ("Waterproof upper material", "waterproof"), ("Best gift for her", "best"), ("20% off cotton sheets", "Prices"),
    ("Classic clog soft foam", "not in listing"), ("", "not in listing"),
])
def test_bad_claims_say_why(text, why):
    assert why in " ".join(claims.problems(text, LISTING, CONFIG))


# --- rendering

def test_photo_is_never_cropped(tmp_path):
    for size in ((400, 1600), (1600, 400), (800, 800)):
        Image.new("RGB", size, "red").save(tmp_path / "p.png")
        card = edit.photo_card(tmp_path / "p.png", CONFIG["overlay"])
        w, h = card.width - 2 * edit.PAD - 10, card.height - 2 * edit.PAD - 10
        assert w / h == pytest.approx(size[0] / size[1], rel=0.03)
        assert w + 10 <= 260 and h + 10 <= 346


def test_finished_video(tmp_path):
    """Full render: exact format, photo colors kept, and the second pair appears exactly at the cut."""
    colors = [(200, 30, 40), (30, 160, 60), (40, 60, 200), (230, 200, 40)]
    photos = []
    for i, c in enumerate(colors):
        photos.append(tmp_path / f"{i}.png")
        Image.new("RGB", (600, 600), c).save(photos[-1])
    clips = placeholder.make_clips("handbags", "left_column", tmp_path / "clips")
    out = tmp_path / "final.mp4"
    config = {**CONFIG, "overlay": {**CONFIG["overlay"], "opacity": 1}}
    edit.render(clips, photos, "Roomy zip top tote", "left_column", config, tmp_path / "work", out)
    assert edit.file_problems(out) == []
    for number, pair in ((0, colors[:2]), (119, colors[:2]), (120, colors[2:]), (239, colors[2:])):
        img = Image.open(edit.frame(out, number, tmp_path / "f.png")).convert("RGB")
        for (x, y), want in zip(layouts.LAYOUTS["left_column"]["photos"], pair):
            got = img.getpixel((round(x * 1080) + 130, round(y * 1920) + 130))
            assert max(abs(a - b) for a, b in zip(got, want)) <= 6, (number, got, want)


def test_short_clip_is_refused(tmp_path):
    edit.run("ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=red:s=90x160:d=3", tmp_path / "c.mp4")
    with pytest.raises(ValueError, match="less than 4 seconds"):
        edit.clip_filter(0, tmp_path / "c.mp4", 0)
