"""The on-screen line must be copied from the listing and free of banned wording."""
from __future__ import annotations

import re


def words(text: str) -> str:
    return " " + " ".join(re.findall(r"[a-z0-9]+", text.lower().replace("'", "").replace("’", ""))) + " "


def source_line(text: str, listing: str):
    """The listing line that contains this exact wording, or None."""
    return next((line.strip() for line in listing.splitlines() if words(text) in words(line)), None)


def problems(text: str, listing: str, config: dict) -> list:
    out = []
    count = len(text.split())
    if not 3 <= count <= 6:
        out.append(f"Use 3 to 6 words, not {count}.")
    if re.search(r"[$€£]|\d\s*(%|percent)\s*off\b|\b\d+\.\d\d\b|\b\d+\s*(dollars|bucks|usd)\b", text.lower()):
        out.append("Prices and discounts are not allowed.")
    for group in [*config["banned_text"], *config["exclude_words"].values()]:
        out += [f"'{w}' is not allowed." for w in group if words(w) in words(text)]
    if not text.strip() or source_line(text, listing) is None:
        out.append("This wording is not in listing.txt.")
    return out
