"""Make one video. Only the free dry run exists so far."""
from __future__ import annotations

from datetime import datetime

from . import claims, db, edit, layouts, placeholder
from .files import ROOT, load_yaml


def dry_run(category: str, layout: str | None = None):
    """Run the whole edit on drawn placeholders. Makes no paid calls. Returns the output folder."""
    config = load_yaml("config.yaml")
    text = placeholder.SAMPLES[category][0]
    bad = claims.problems(text, placeholder.LISTING, config)
    if layout:
        bad += layouts.problems(layouts.LAYOUTS[layout], config)
    if bad:
        raise SystemExit("Cannot make this video:\n" + "\n".join(f"- {b}" for b in bad))
    conn = db.connect()
    with conn:
        used = [r["layout"] for r in conn.execute("SELECT layout FROM runs WHERE dry_run=1 ORDER BY rowid")]
        layout = layout or layouts.choose(used, config)
        run_id = f"dry-{datetime.now():%Y%m%d-%H%M%S-%f}"[:-3]
        conn.execute("INSERT INTO runs VALUES (?,?,?,?,?,?,?)", (run_id, None, 1, layout, text, "started", db.now()))
    work, out = ROOT / "work" / run_id, ROOT / "output" / run_id
    photos = placeholder.make_photos(category, work / "photos")
    clips = placeholder.make_clips(category, layout, work / "clips")
    edit.render(clips, photos, text, layout, config, work, out / "final.mp4")
    edit.contact_sheet(out / "final.mp4", photos, work, out / "contact_sheet.jpg")
    with conn:
        conn.execute("UPDATE runs SET status='finished' WHERE id=?", (run_id,))
    conn.close()
    return out, layout
