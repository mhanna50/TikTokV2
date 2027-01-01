"""Where the two photos, the text and the product go. Boxes are (x, y, width, height) as shares of the frame."""
from __future__ import annotations

from .files import load_yaml

W, H = 1080, 1920
CARD_MAX_H = 0.18  # a tall photo is made smaller to fit, never cropped

# photos: top-left corner of each photo. text: box the line is centered in.
# product: area kept clear for the product, hands or foot.
LAYOUTS = {
    "top_step_down":   dict(photos=[(.05, .11), (.58, .14)], text=(.05, .70, .79, .09), product=(.04, .34, .92, .35)),
    "top_step_up":     dict(photos=[(.05, .14), (.58, .11)], text=(.05, .70, .79, .09), product=(.04, .34, .92, .35)),
    "bottom_step_down": dict(photos=[(.05, .57), (.58, .60)], text=(.05, .11, .79, .09), product=(.04, .21, .92, .35)),
    "bottom_step_up":  dict(photos=[(.05, .60), (.58, .57)], text=(.05, .11, .79, .09), product=(.04, .21, .92, .35)),
    "left_column":     dict(photos=[(.05, .12), (.09, .36)], text=(.05, .70, .79, .09), product=(.36, .11, .62, .57)),
    "left_column_low": dict(photos=[(.09, .24), (.05, .48)], text=(.05, .11, .79, .09), product=(.36, .22, .62, .57)),
    "right_column":    dict(photos=[(.60, .12), (.56, .36)], text=(.05, .70, .79, .09), product=(.02, .11, .52, .57)),
    "right_column_low": dict(photos=[(.56, .24), (.60, .48)], text=(.05, .11, .79, .09), product=(.02, .22, .52, .57)),
    "diagonal_down":   dict(photos=[(.05, .11), (.60, .61)], text=(.05, .65, .52, .11), product=(.04, .31, .92, .29)),
    "diagonal_up":     dict(photos=[(.60, .11), (.05, .61)], text=(.32, .65, .52, .11), product=(.04, .31, .92, .29)),
}


def overlap(a, b) -> bool:
    return a[0] < b[0] + b[2] and b[0] < a[0] + a[2] and a[1] < b[1] + b[3] and b[1] < a[1] + a[3]


def problems(layout: dict, config: dict) -> list:
    """Why a layout breaks the placement rules. Includes the drift, so photos stay legal while moving."""
    m, overlay = config["safe_margins"], config["overlay"]
    dx, dy = overlay["drift_px"] / W, overlay["drift_px"] / H
    w = overlay["width_pct"] / 100
    cards = [(x - dx, y - dy, w + 2 * dx, CARD_MAX_H + 2 * dy) for x, y in layout["photos"]]
    boxes = [("photo 1", cards[0]), ("photo 2", cards[1]), ("text", layout["text"])]
    out = []
    for name, (x, y, bw, bh) in boxes:
        if (x < m["left"] - 1e-9 or y < m["top"] - 1e-9
                or x + bw > 1 - m["right"] + 1e-9 or y + bh > 1 - m["bottom"] + 1e-9):
            out.append(f"{name} is outside the safe area")
        if overlap((x, y, bw, bh), layout["product"]):
            out.append(f"{name} covers the product")
    for i, (name, box) in enumerate(boxes):
        out += [f"{name} overlaps {other}" for other, b in boxes[i + 1:] if overlap(box, b)]
    return out


def choose(history: list, config: dict | None = None) -> str:
    """The layout used longest ago (history is oldest first). Never the one used last."""
    config = config or load_yaml("config.yaml")
    usable = [name for name, layout in LAYOUTS.items() if not problems(layout, config)]
    if len(usable) < 2:
        raise SystemExit("Fewer than 2 layouts fit safe_margins and overlay in config.yaml. Make the margins smaller.")
    last_used = {name: i for i, name in enumerate(history)}
    return min(usable, key=lambda name: last_used.get(name, -1))
