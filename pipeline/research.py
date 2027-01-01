"""Phase 1: score imported products and write the shortlist and its checklists."""
from __future__ import annotations

import csv
import json
from datetime import date
from pathlib import Path

from . import brands, db, scoring
from .files import ROOT, load_yaml, save_yaml
from .products import COLUMNS, UNKNOWN, clean_rows

CHECKLIST = """Checklist for: {name}
Product id: {id}
Link: {link}

Do these in the TikTok app yourself:
[ ] Shop name, and does it show the blue check or Official Shop badge?
[ ] Commission rate, and is a free sample available?
[ ] Do the brand's affiliate terms allow AI-generated content? (yes / no / not stated)
[ ] May you use the listing photos?
[ ] Paste the listing text into listing.txt in this folder
[ ] Save 4 to 6 real product photos in this folder, including the back or another angle
"""


def fmt(value, prefix="", suffix=""):
    return UNKNOWN if value == UNKNOWN else f"{prefix}{value:,.10g}{suffix}"


def write_template(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "x", newline="", encoding="utf-8") as f:
        csv.writer(f).writerow(COLUMNS)


def report(picks, left_out, problems, notes, config, today) -> str:
    lines = [f"# Shortlist, {today}", ""]
    rules = config["scoring"]
    for n, p in enumerate(picks, 1):
        dollars = scoring.measures(p, today)["commission"]
        dollars = UNKNOWN if dollars == UNKNOWN else f"${dollars:.2f}"
        lines += [
            f"## {n}. {p['name']}: {p['score']:g}/100",
            f"- Brand: {p['brand']} ({p['brand_size']}, {p['brand_status']}), {p['category']}",
            f"- Shop: {p['shop']}. Link: {p['link']}",
            f"- Price {fmt(p['price'], '$')}, commission {fmt(p['commission_pct'], suffix='%')} ({dollars} per sale)",
            f"- Units {fmt(p['units_sold'])}, growth {fmt(p['growth_pct'], suffix='%')}, "
            f"rating {fmt(p['rating'])}, creators {fmt(p['creators'])}",
            f"- Launched {p['launch_date']}. Data from {p['data_date']}",
            f"- Sources: {p['sources']}",
            "- Points: " + ", ".join(f"{k} {v:g}/{rules[k]['points']}" for k, v in p["breakdown"].items()),
        ]
        if p["unknown"]:
            lines.append(f"- **Unknown, scored 0:** {', '.join(p['unknown'])}")
        lines += [f"- Product id: `{p['id']}`", ""]
    for title, items in (("Notes", notes), ("Left out", left_out), ("Rows to fix", problems)):
        if items:
            lines += [f"## {title}", *(f"- {i}" for i in items), ""]
    return "\n".join(lines)


def run(rows: list, source: str, today: date | None = None, notes=(), finish=None) -> str:
    """Score rows and write the shortlist. finish(picks) may add details such as the shop name."""
    today = today or date.today()
    config, brand_data = load_yaml("config.yaml"), load_yaml("brands.yaml")
    products, problems = clean_rows(rows, config["categories"])
    if not products:
        raise SystemExit("No usable products.\n" + "\n".join(problems))

    left_out, eligible = [], []
    for p in products:
        reason = scoring.exclusion(p, config)
        if reason:
            left_out.append(f"{p['name']}: {reason}")
        else:
            eligible.append(p)

    added, skipped = brands.add_new(brand_data, eligible, config["new_brands_per_run_max"], today)
    paused = brands.pause_falling(brand_data, products, config["pause_brand_min_falling_products"], today)

    candidates = []
    for p in eligible:
        brand = brands.find(brand_data, p["brand"])
        if brand is None:
            left_out.append(f"{p['name']}: new brand {p['brand']}; {skipped[p['brand']]}")
        elif brand["status"] == "paused":
            left_out.append(f"{p['name']}: {brand['name']} is paused")
        else:
            p["brand_size"], p["brand_status"] = str(brand["size"]), str(brand["status"])
            p["score"], p["breakdown"], p["unknown"] = scoring.score(p, config["scoring"], today)
            candidates.append(p)
    picks = scoring.shortlist(candidates, config)

    extra = finish(picks) if finish and picks else []

    notes = [*notes, *extra] + [f"New brand added as unverified: {b}" for b in added] + [f"Brand paused: {b}" for b in paused]
    for size, share in config["brand_mix"].items():
        want, got = round(config["shortlist_size"] * share), sum(p["brand_size"] == size for p in picks)
        if got < want:
            notes.append(f"Only {got} of {want} {size}-brand products qualified; the gap is left open")
    missing = [c for c in config["categories"] if c not in {p["category"] for p in picks}]
    if missing:
        notes.append(f"No product qualified in: {', '.join(missing)}")

    text = report(picks, left_out, problems, notes, config, today)
    with db.connect() as conn:
        for p in candidates:
            db.save_product(conn, p, p["score"], p["breakdown"])
        conn.execute("INSERT INTO research_runs (created_at, source, shortlist) VALUES (?,?,?)",
                     (db.now(), source, json.dumps([p["id"] for p in picks])))
    for p in picks:
        folder = ROOT / "inbox" / p["id"]
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "checklist.txt").write_text(CHECKLIST.format(**p), encoding="utf-8")
    (ROOT / "research").mkdir(exist_ok=True)
    (ROOT / "research" / f"shortlist-{today}.md").write_text(text, encoding="utf-8")
    if added or paused:
        save_yaml("brands.yaml", brand_data)
    return text
