"""Checkpoint A: a product is approved only when every answer allows it."""
from __future__ import annotations

from pathlib import Path

PHOTOS = {".jpg", ".jpeg", ".png", ".webp"}


def blockers(answers: dict, folder: Path) -> list:
    """Everything still standing in the way. An empty list means approve."""
    out = []
    if answers["badge"] != "yes":
        out.append("The blue check or Official Shop badge is not confirmed.")
    if not answers["real_footage"]:
        if answers["ai_allowed"] == "not-stated":
            out.append("AI terms are not stated. Please ask the brand, then run this again.")
        elif answers["ai_allowed"] != "yes":
            out.append("The brand does not allow AI content. You can film both clips yourself: add --real-footage.")
    if answers["photos_allowed"] != "yes":
        out.append("You do not have permission to use the listing photos.")
    listing = folder / "listing.txt"
    if not listing.is_file() or not listing.read_text(encoding="utf-8", errors="replace").strip():
        out.append(f"Listing text is missing: {listing}")
    photos = [f for f in folder.glob("*") if f.suffix.lower() in PHOTOS] if folder.is_dir() else []
    if not 4 <= len(photos) <= 6:
        out.append(f"Need 4 to 6 product photos (JPG, PNG or WEBP) in {folder}; found {len(photos)}.")
    return out
