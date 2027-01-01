from __future__ import annotations

import argparse
import json
from pathlib import Path

import requests

from . import approval, db, layouts, make, photos, placeholder, preflight, research
from .files import ROOT, load_yaml

LATER = {"reject": 5, "results": 6}


def cmd_research(args) -> int:
    path = Path(args.file) if args.file else ROOT / "inbox" / "products.csv"
    if not path.exists():
        if args.file:
            print(f"File not found: {path}")
            return 1
        research.write_template(path)
        print(f"Manual mode: I made an empty sheet at {path}\n"
              "Fill in one product per row, leave anything you can't see blank, then run research again.")
        return 0
    print(research.run(path))
    return 0


def cmd_approve(args) -> int:
    with db.connect() as conn:
        row = db.get_product(conn, args.product_id)
        if row is None:
            print(f"Unknown product id: {args.product_id}. Run status to see the list.")
            return 1
        answers = {k: getattr(args, k) for k in ("badge", "ai_allowed", "photos_allowed", "real_footage")}
        problems = approval.blockers(answers, ROOT / "inbox" / row["id"])
        if problems:
            # Answers that no longer pass also withdraw an earlier approval.
            conn.execute("UPDATE products SET status='candidate', approval=NULL, footage_mode=NULL WHERE id=?",
                         (row["id"],))
            print("Not approved yet:\n" + "\n".join(f"- {p}" for p in problems))
            return 1
        conn.execute("UPDATE products SET status='approved', approval=?, footage_mode=?, updated_at=? WHERE id=?",
                     (json.dumps(answers), "real" if args.real_footage else "generated", db.now(), row["id"]))
    print(f"Approved: {json.loads(row['data'])['name']}")
    return 0


def cmd_status(args) -> int:
    config = load_yaml("config.yaml")
    print(f"Caps: ${config['cost_cap_per_video_usd']} per video, ${config['cost_cap_per_month_usd']} per month")
    with db.connect() as conn:
        rows = conn.execute("SELECT * FROM products ORDER BY status, score DESC").fetchall()
    for r in rows:
        print(f"{r['status']:<10} {r['score']:>5g}  {r['id']}  {json.loads(r['data'])['name']}")
    if not rows:
        print("No products yet. Run research first.")
    return 0


def cmd_photos(args) -> int:
    with db.connect() as conn:
        row = db.get_product(conn, args.product_id)
    if row is None:
        print(f"Unknown product id: {args.product_id}. Run status to see the list.")
        return 1
    folder = ROOT / "inbox" / row["id"]
    try:
        saved = photos.collect(args.page, folder / "found")
    except (ValueError, requests.RequestException) as e:
        print(f"Could not collect photos: {e}")
        return 1
    print(f"Saved {len(saved)} photos in {folder / 'found'}\n"
          f"Move 4 to 6 that show the same color and version into {folder}.\n"
          "You still need the brand's permission before approving the product.")
    return 0 if saved else 1


def cmd_make(args) -> int:
    if not args.dry_run:
        print("Real videos are not built yet; they arrive in build steps 4 and 5. Try: make --dry-run")
        return 1
    folder, layout = make.dry_run(args.category, args.layout)
    print(f"Layout {layout}. Saved in {folder}")
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="python -m pipeline")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("preflight", help="check tools and keys")
    p = sub.add_parser("research", help="score products and write a shortlist")
    p.add_argument("file", nargs="?", help="CSV or JSON file (default: inbox/products.csv)")
    p = sub.add_parser("approve", help="record your Checkpoint A answers")
    p.add_argument("product_id")
    p.add_argument("--badge", choices=["yes", "no"], required=True)
    p.add_argument("--ai-allowed", choices=["yes", "no", "not-stated"], required=True)
    p.add_argument("--photos-allowed", choices=["yes", "no"], required=True)
    p.add_argument("--real-footage", action="store_true", help="you film both clips yourself")
    p = sub.add_parser("photos", help="collect photos from the brand's own product page")
    p.add_argument("product_id")
    p.add_argument("page", help="https address of the product on the brand's own site")
    sub.add_parser("status", help="list products and caps")
    p = sub.add_parser("make", help="make a video (only --dry-run so far)")
    p.add_argument("product_id", nargs="?")
    p.add_argument("--dry-run", action="store_true", help="free sample from drawn placeholders")
    p.add_argument("--category", choices=list(placeholder.SAMPLES), default="womens_shoes", help="dry run only")
    p.add_argument("--layout", choices=list(layouts.LAYOUTS))
    for name, step in LATER.items():
        sub.add_parser(name, help=f"not built yet (step {step})")
    args, extra = parser.parse_known_args(argv)
    if args.command in LATER:
        print(f"'{args.command}' is not built yet. It arrives in build step {LATER[args.command]}.")
        return 1
    if extra:
        parser.error(f"unrecognized arguments: {' '.join(extra)}")
    if args.command == "preflight":
        return 0 if preflight.run() else 1
    return {"research": cmd_research, "approve": cmd_approve, "status": cmd_status,
            "make": cmd_make, "photos": cmd_photos}[args.command](args)
