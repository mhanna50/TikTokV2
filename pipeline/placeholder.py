"""Drawn stand-ins for photos and clips, so the editing can be tried without paying for anything."""
from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from .edit import run
from .layouts import LAYOUTS, H, W

LISTING = "Placeholder listing\nSoft slip on design\nRoomy zip top tote\nFour piece sheet set\n"
SAMPLES = {
    "womens_shoes": ("Soft slip on design", "#c8553d", (900, 520)),
    "handbags": ("Roomy zip top tote", "#2f6690", (760, 800)),
    "bedding": ("Four piece sheet set", "#6a8d73", (980, 620)),
}
ROOMS = [("#e9dcc9", "#b08968"), ("#d5dfe5", "#7f9aa8")]


def draw_product(category: str) -> Image.Image:
    _, color, size = SAMPLES[category]
    img = Image.new("RGBA", size)
    d = ImageDraw.Draw(img)
    w, h = size
    if category == "womens_shoes":
        d.polygon([(40, 90), (330, 60), (420, 210), (700, 290), (860, 380), (870, 440), (40, 440)], fill=color)
        d.ellipse((60, 40, 340, 140), fill="#7d2e1f")
        d.rounded_rectangle((25, 425, 885, 500), 35, fill="#f4efe6", outline="#a89f91", width=5)
    elif category == "handbags":
        d.arc((200, 20, w - 200, 480), 180, 360, fill="#1d4460", width=34)
        d.polygon([(90, 250), (w - 90, 250), (w - 20, h - 30), (20, h - 30)], fill=color)
        d.line((95, 300, w - 95, 300), fill="#e0c068", width=12)
        d.rounded_rectangle((w // 2 - 40, 360, w // 2 + 40, 430), 12, fill="#e0c068")
    else:
        d.rounded_rectangle((40, 20, w - 40, 320), 40, fill="#8b6b4e")
        for x in (110, 520):
            d.rounded_rectangle((x, 170, x + 350, 330), 50, fill="#f7f4ee", outline="#cfc8ba", width=5)
        d.rounded_rectangle((20, 290, w - 20, h - 40), 50, fill=color)
        d.rounded_rectangle((20, 290, w - 20, 370), 40, fill="#dfe9e1")
    return img


def make_photos(category: str, folder: Path) -> list:
    folder.mkdir(parents=True, exist_ok=True)
    product, out = draw_product(category), []
    for i, size in enumerate([(900, 900), (900, 1200), (1000, 900), (900, 900)], 1):
        img = Image.new("RGB", size, ["#ffffff", "#f3f3f3", "#faf6ef", "#eef2f5"][i - 1])
        item = product.transpose(Image.FLIP_LEFT_RIGHT) if i % 2 == 0 else product
        item.thumbnail((size[0] - 120, size[1] - 160))
        img.paste(item, ((size[0] - item.width) // 2, (size[1] - item.height) // 2), item)
        ImageDraw.Draw(img).text((40, 30), f"SAMPLE PHOTO {i}", fill="#888888", font=ImageFont.load_default(52))
        out.append(folder / f"photo{i}.jpg")
        img.save(out[-1], quality=95)
    return out


def make_clips(category: str, layout_name: str, folder: Path) -> list:
    """Two 5-second clips shaped like the video model's output: 1080x1890, 24 fps, with sound."""
    folder.mkdir(parents=True, exist_ok=True)
    x, y, w, h = LAYOUTS[layout_name]["product"]
    sway, out = 20, []
    for shot, (wall, floor) in enumerate(ROOMS, 1):
        scene = Image.new("RGB", (W, 1890), wall)
        d = ImageDraw.Draw(scene)
        d.rectangle((0, round((y + h * 0.75) * 1890), W, 1890), fill=floor)
        d.text((60, 1740), f"PLACEHOLDER CLIP {shot}", fill="white", font=ImageFont.load_default(48))
        product = draw_product(category)
        scale = min((w * W - 2 * sway) / product.width, (h * 1890 - 30) / product.height) * (1 if shot == 1 else 0.9)
        product = product.resize((round(product.width * scale), round(product.height * scale)), Image.LANCZOS)
        scene.save(folder / f"scene{shot}.png")
        product.save(folder / f"product{shot}.png")
        px, py = (x + w / 2) * W - product.width / 2, (y + h / 2) * 1890 - product.height / 2
        out.append(folder / f"clip{shot}.mp4")
        run("ffmpeg", "-y", "-v", "error", "-loop", 1, "-framerate", 24, "-i", folder / f"scene{shot}.png",
            "-loop", 1, "-framerate", 24, "-i", folder / f"product{shot}.png", "-f", "lavfi", "-i", "sine=220",
            "-filter_complex", f"[0][1]overlay=x='{px:.0f}+{sway}*sin(2*PI*t/5)':y={py:.0f}:format=gbrp,"
            "scale=out_color_matrix=bt709,format=yuv420p[v]", "-map", "[v]", "-map", "2:a", "-t", 5,
            "-c:v", "libx264", "-crf", 16, "-colorspace", "bt709", "-c:a", "aac", out[-1])
    return out
