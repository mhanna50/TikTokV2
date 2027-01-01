import shutil
from datetime import date
from pathlib import Path

import pytest

from pipeline import approval, brands, cli, db, files, products, research, scoring

REPO = Path(__file__).resolve().parent.parent
TODAY = date(2027, 1, 1)
CONFIG = files.load_yaml("config.yaml")


def row(**kw):
    base = dict(name="Everyday Slip-On", brand="Crocs", category="womens_shoes", price="$50", growth_pct="100%",
                rating="5", commission_pct="20%", creators="50", launch_date="2026-12-20", visual="10",
                data_date="2027-01-01")
    return {**base, **kw}


def item(**kw):
    return products.clean(row(**kw), CONFIG["categories"])


@pytest.fixture
def root(tmp_path, monkeypatch):
    for name in ("config.yaml", "brands.yaml"):
        shutil.copy(REPO / name, tmp_path)
    for module in (files, db, research, cli):
        monkeypatch.setattr(module, "ROOT", tmp_path)
    return tmp_path


def run(root, rows):
    return research.run(rows, "test", TODAY)


# --- scoring

def test_points_match_the_brief():
    rules = CONFIG["scoring"]
    assert {k: v["points"] for k, v in rules.items()} == dict(
        growth=25, commission=20, creators=20, rating=15, newness=10, visual=10)
    assert scoring.score(item(), rules, TODAY)[0] == 100


def test_unknown_scores_zero_and_is_flagged():
    total, points, unknown = scoring.score(
        item(growth_pct="", price="", creators="n/a", rating="", launch_date="", visual=""), CONFIG["scoring"], TODAY)
    assert total == 0
    assert unknown == ["growth", "commission", "creators", "rating", "newness", "visual"]


def test_scores_scale_and_stay_in_range():
    points = scoring.score(item(growth_pct="50", commission_pct="10"), CONFIG["scoring"], TODAY)[1]
    assert points["growth"] == 12.5 and points["commission"] == 10
    points = scoring.score(item(growth_pct="-40", creators="90k"), CONFIG["scoring"], TODAY)[1]
    assert points["growth"] == 0 and points["creators"] == 0


@pytest.mark.parametrize("kw,left_out", [
    (dict(rating="4.2"), True), (dict(rating="4.3"), False), (dict(rating=""), False),
    (dict(name="Designer-Style Tote"), True), (dict(name="Orthopedic Sandal"), True),
    (dict(name="COOLING Sheet Set"), True), (dict(name="Duped Name Clog"), False),
])
def test_exclusions(kw, left_out):
    assert bool(scoring.exclusion(item(**kw), CONFIG)) is left_out


# --- reading rows

@pytest.mark.parametrize("text,value", [
    ("$1,299.50", 1299.5), ("1.2k", 1200), ("3M", 3e6), ("-12%", -12), ("$12.99 - $25", 12.99),
    ("", "unknown"), ("N/A", "unknown"), (0, 0),
])
def test_numbers(text, value):
    assert products.parse_number(text) == value


@pytest.mark.parametrize("kw", [dict(price="cheap"), dict(rating="45"), dict(launch_date="1/2/26"),
                                dict(category="toys"), dict(name="")])
def test_bad_rows_are_refused(kw):
    with pytest.raises(products.BadRow):
        item(**kw)


def test_ids_cannot_escape_the_inbox():
    assert "/" not in item(name="../../etc", brand="..")["id"]
    assert item(link="https://shop.tiktok.com/view/product/1729384756102938475?x=1")["id"] == "1729384756102938475"


# --- shortlist and brands

def test_shortlist_is_twelve_split_evenly():
    pool = [dict(id=f"{size}{cat}{s}", brand=f"{cat}{s}", brand_size=size, category=cat, score=s)
            for size in ("big", "small") for cat in CONFIG["categories"]
            for s in ((90, 85, 80) if cat == "bedding" else (40, 35, 30))]
    picks = scoring.shortlist(pool, CONFIG)
    assert [p["brand_size"] for p in picks] == ["big"] * 6 + ["small"] * 6
    groups = [(p["brand_size"], p["category"]) for p in picks]
    assert all(groups.count(g) == 2 for g in groups)


def test_shortlist_prefers_another_brand_but_fills_up_if_there_is_none():
    def p(n, brand, score):
        return dict(id=str(n), brand=brand, brand_size="big", category="womens_shoes", score=score)
    picks = scoring.shortlist([p(n, "Crocs", 90 - n) for n in range(8)] + [p(9, "HEYDUDE", 10)], CONFIG)
    assert len(picks) == 6 and "HEYDUDE" in {x["brand"] for x in picks}


def test_gap_is_reported_not_filled(root):
    text = run(root, [row(name=f"Clog {i}") for i in range(8)])
    assert text.count("Product id:") == 6
    assert "Only 0 of 6 small-brand" in text


def test_new_brands_are_capped_and_unverified(root):
    run(root, [row(name=f"P{i}", brand=f"New{i}", brand_size="small") for i in range(7)])
    data = files.load_yaml("brands.yaml")
    new = [b for b in data["brands"] if b["name"].startswith("New")]
    assert len(new) == 5 and all(b["status"] == "unverified" and b["history"] for b in new)


def test_new_brand_without_size_is_asked_about(root):
    assert "big or small" in run(root, [row(), row(name="X", brand="Mystery")])


def test_falling_brand_is_paused_and_notes_survive(root):
    data = files.load_yaml("brands.yaml")
    brands.find(data, "crocs")["notes"] = "my note"
    files.save_yaml("brands.yaml", data)
    text = run(root, [row(name="A", growth_pct="-5"), row(name="B", growth_pct="-9")])
    crocs = brands.find(files.load_yaml("brands.yaml"), "Crocs")
    assert crocs["status"] == "paused" and "falling" in crocs["history"][-1]
    assert crocs["notes"] == "my note" and "Crocs is paused" in text
    assert "never changes or deletes notes" in (root / "brands.yaml").read_text()


# --- approval

def test_approval_needs_everything_and_survives_new_research(root):
    run(root, [row()])
    pid = item()["id"]
    yes = ["approve", pid, "--badge", "yes", "--photos-allowed", "yes", "--ai-allowed"]
    assert cli.main(yes + ["yes"]) == 1  # no listing or photos yet
    folder = root / "inbox" / pid
    (folder / "listing.txt").write_text("Foam clog")
    for i in range(4):
        (folder / f"{i}.jpg").touch()
    assert cli.main(yes + ["not-stated"]) == 1
    assert cli.main(yes + ["no"]) == 1
    assert cli.main(yes + ["no", "--real-footage"]) == 0
    assert cli.main(yes + ["yes"]) == 0
    run(root, [row(price="45")])
    with db.connect() as conn:
        assert db.get_product(conn, pid)["status"] == "approved"
    assert cli.main(yes + ["not-stated"]) == 1  # a changed answer withdraws it
    with db.connect() as conn:
        assert db.get_product(conn, pid)["status"] == "candidate"


def test_badge_and_photo_permission_block(tmp_path):
    answers = dict(badge="no", ai_allowed="yes", photos_allowed="no", real_footage=False)
    text = " ".join(approval.blockers(answers, tmp_path))
    assert "badge" in text and "permission" in text


def test_manual_mode_makes_a_sheet_once(root):
    assert cli.main(["research", "--manual"]) == 0
    assert (root / "inbox/products.csv").read_text().startswith("name,brand")
