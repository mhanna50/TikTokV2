"""Build final.mp4 from two clips, the real photos and one line of text, using ffmpeg."""
from __future__ import annotations

import json
import subprocess
from pathlib import Path

from PIL import Image, ImageChops, ImageCms, ImageDraw, ImageFilter, ImageFont, ImageOps

from .layouts import CARD_MAX_H, LAYOUTS, H, W

FPS, SHOT_FRAMES = 30, 120  # two 4-second shots = 8.0 seconds
PAD = 48  # room around a photo for its shadow


def run(*cmd) -> str:
    done = subprocess.run([str(c) for c in cmd], capture_output=True, text=True)
    if done.returncode:
        raise RuntimeError(f"{cmd[0]} failed:\n{done.stderr[-1500:]}")
    return done.stdout


def probe(path: Path) -> dict:
    return json.loads(run("ffprobe", "-v", "error", "-count_frames", "-show_streams", "-show_format", "-of", "json", path))


def open_photo(path: Path) -> Image.Image:
    """Load a photo upright and in standard sRGB, so its colors look right in the video."""
    img = Image.open(path)
    profile = img.info.get("icc_profile")
    img = ImageOps.exif_transpose(img)
    if profile and img.mode == "RGB":
        import io
        img = ImageCms.profileToProfile(img, io.BytesIO(profile), ImageCms.createProfile("sRGB"))
    if img.mode in ("RGBA", "LA", "P"):
        img = img.convert("RGBA")
        img = Image.alpha_composite(Image.new("RGBA", img.size, "white"), img)
    return img.convert("RGB")


def rounded(size, radius) -> Image.Image:
    big = Image.new("L", (size[0] * 4, size[1] * 4))
    ImageDraw.Draw(big).rounded_rectangle((0, 0, big.width - 1, big.height - 1), radius * 4, fill=255)
    return big.resize(size, Image.LANCZOS)


def photo_card(path: Path, overlay: dict) -> Image.Image:
    """The whole photo (never cropped) with rounded corners, a thin white border and a soft shadow."""
    border = 5
    max_w, max_h = round(W * overlay["width_pct"] / 100), round(H * CARD_MAX_H)
    photo = ImageOps.contain(open_photo(path), (max_w - 2 * border, max_h - 2 * border), Image.LANCZOS)
    size = (photo.width + 2 * border, photo.height + 2 * border)
    face = Image.new("RGBA", size, "white")
    face.paste(photo, (border, border), rounded(photo.size, 22))
    face.putalpha(rounded(size, 26))

    card = Image.new("RGBA", (size[0] + 2 * PAD, size[1] + 2 * PAD))
    shade = Image.new("L", card.size)
    shade.paste(rounded(size, 26).point(lambda v: v * 0.4), (PAD, PAD + 10))
    shade = shade.filter(ImageFilter.GaussianBlur(14))
    # No shadow under the photo itself, or it would darken the photo's colors.
    hole = Image.new("L", card.size)
    hole.paste(rounded(size, 26), (PAD, PAD))
    card.putalpha(ImageChops.multiply(shade, ImageChops.invert(hole)))
    card.paste(face, (PAD, PAD), rounded(size, 26))
    card.putalpha(card.getchannel("A").point(lambda v: round(v * overlay["opacity"])))
    return card


def text_image(text: str, box) -> Image.Image:
    """White text on a dark pill, as large as fits the box in one or two lines."""
    max_w, max_h = round(box[2] * W), round(box[3] * H)
    parts = text.split()
    options = [text] + [" ".join(parts[:i]) + "\n" + " ".join(parts[i:]) for i in range(1, len(parts))]
    ruler = ImageDraw.Draw(Image.new("L", (1, 1)))
    for size in range(72, 35, -2):
        font = ImageFont.load_default(size)
        style = dict(font=font, spacing=size // 4, stroke_width=1, align="center")
        fits = []
        for option in options:
            l, t, r, b = ruler.multiline_textbbox((0, 0), option, **style)
            if r - l + 64 <= max_w and b - t + 44 <= max_h:
                fits.append((r - l, option, (l, t, r, b)))
        if fits:
            one_line = [f for f in fits if "\n" not in f[1]]
            width, option, (l, t, r, b) = one_line[0] if one_line else min(fits)
            img = Image.new("RGBA", (round(r - l) + 64, round(b - t) + 44), (20, 20, 20, 0))
            img.putalpha(rounded(img.size, 30).point(lambda v: round(v * 0.72)))
            ImageDraw.Draw(img).multiline_text((32 - l, 22 - t), option, fill="white", stroke_fill="white", **style)
            return img
    raise ValueError("The text is too long to be readable on a phone.")


def clip_filter(i: int, path: Path, start: float) -> str:
    info = probe(path)
    video = next(s for s in info["streams"] if s["codec_type"] == "video")
    length = float(video.get("duration") or info["format"]["duration"])
    if length - start < 4 - 0.02:
        raise ValueError(f"{path.name} has less than 4 seconds after {start:g}s.")
    known = video.get("color_space") not in (None, "unknown")
    matrix = "" if known else ":in_color_matrix=bt709"
    return (f"[{i}:v]trim=start={start},setpts=PTS-STARTPTS,fps={FPS},"
            f"scale={W}:{H}:force_original_aspect_ratio=increase:flags=lanczos{matrix},crop={W}:{H},setsar=1,"
            f"format=gbrp,tpad=stop_mode=clone:stop=2,trim=end_frame={SHOT_FRAMES},setpts=N/{FPS}/TB[c{i}]")


def render(clips, photos, text: str, layout_name: str, config: dict, work: Path, out: Path, starts=(0.0, 0.0)) -> None:
    layout, overlay = LAYOUTS[layout_name], config["overlay"]
    if len(photos) < 2:
        raise ValueError("Two product photos are needed.")
    pairs = [photos[:2], photos[2:4]] if len(photos) >= 4 else [photos[:2]]
    work.mkdir(parents=True, exist_ok=True)
    out.parent.mkdir(parents=True, exist_ok=True)

    filters = [clip_filter(i, c, s) for i, (c, s) in enumerate(zip(clips, starts))]
    filters.append("[c0][c1]concat=n=2:v=1:a=0[v0]")
    images, last = [], "v0"

    def add(img, x, y, enable=""):
        nonlocal last
        path = work / f"overlay{len(images)}.png"
        img.save(path)
        images.append(path)
        n = len(images)
        filters.append(f"[{last}][{n + 1}:v]overlay=x='{x}':y='{y}':format=gbrp{enable}[v{n}]")
        last = f"v{n}"

    drift = overlay["drift_px"]
    for p, pair in enumerate(pairs):
        when = "" if len(pairs) == 1 else f":enable='{'lt' if p == 0 else 'gte'}(n,{SHOT_FRAMES})'"
        for c, photo in enumerate(pair):
            x, y = layout["photos"][c]
            turn = f"2*PI*t/8+{c * 2}"  # the two photos drift out of step
            add(photo_card(photo, overlay), f"{round(x * W) - PAD}+{drift}*sin({turn})",
                f"{round(y * H) - PAD}+{drift}*cos({turn})", when)
    label = text_image(text, layout["text"])
    bx, by, bw, bh = layout["text"]
    add(label, round((bx + bw / 2) * W - label.width / 2), round((by + bh / 2) * H - label.height / 2))
    filters.append(f"[{last}]scale=out_color_matrix=bt709:out_range=tv,format=yuv420p[out]")

    inputs = [a for c in clips for a in ("-i", c)]
    for path in images:
        inputs += ["-loop", "1", "-framerate", FPS, "-t", "8", "-i", path]
    run("ffmpeg", "-y", "-v", "error", *inputs, "-filter_complex", ";".join(filters), "-map", "[out]", "-an",
        "-frames:v", 2 * SHOT_FRAMES, "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-r", FPS,
        "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", "-color_range", "tv",
        "-movflags", "+faststart", out)
    bad = file_problems(out)
    if bad:
        raise RuntimeError("The finished file failed its check: " + "; ".join(bad))


def file_problems(path: Path) -> list:
    """Check the finished file against the required format."""
    info = probe(path)
    video = [s for s in info["streams"] if s["codec_type"] == "video"]
    if not video:
        return ["no video"]
    v = video[0]
    want = {"codec_name": "h264", "width": W, "height": H, "r_frame_rate": f"{FPS}/1",
            "nb_read_frames": str(2 * SHOT_FRAMES), "pix_fmt": "yuv420p"}
    out = [f"{k} is {v.get(k)}, not {good}" for k, good in want.items() if v.get(k) != good]
    if abs(float(info["format"]["duration"]) - 8) > 0.001:
        out.append(f"length is {info['format']['duration']}s, not 8s")
    if len(info["streams"]) > 1:
        out.append("it should be silent")
    return out


def frame(path: Path, number: int, out: Path) -> Path:
    run("ffmpeg", "-y", "-v", "error", "-i", path, "-vf", f"select=eq(n\\,{number})", "-frames:v", "1", out)
    return out


def contact_sheet(video: Path, photos, work: Path, out: Path) -> None:
    """Eight video frames beside the real photos."""
    tw, th, gap = 270, 480, 12
    sheet = Image.new("RGB", (5 * (tw + gap) + gap, 2 * (th + gap) + gap), "white")
    for i in range(8):
        img = Image.open(frame(video, 15 + 30 * i, work / f"frame{i}.png")).convert("RGB").resize((tw, th), Image.LANCZOS)
        sheet.paste(img, (gap + (i % 4) * (tw + gap), gap + (i // 4) * (th + gap)))
    cell = (2 * th + gap) // len(photos)
    for i, photo in enumerate(photos):
        img = ImageOps.contain(open_photo(photo), (tw, cell - gap), Image.LANCZOS)
        sheet.paste(img, (gap + 4 * (tw + gap), gap + i * cell))
    sheet.save(out, quality=92)
