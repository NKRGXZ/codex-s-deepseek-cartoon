#!/usr/bin/env python3
"""Build an installable Codex desktop pet package from a character image."""

import argparse
import json
import os
import shutil
import sys
from pathlib import Path

try:
    import cv2
    import numpy as np
    from PIL import Image, ImageDraw, ImageEnhance, ImageFont
except ImportError:
    print("Missing Python dependencies.", file=sys.stderr)
    print("Install them with: python -m pip install pillow numpy opencv-python-headless", file=sys.stderr)
    sys.exit(2)

CELL_W, CELL_H = 192, 208
COLS, ROWS = 8, 9
ATLAS_W, ATLAS_H = COLS * CELL_W, ROWS * CELL_H
FRAME_COUNTS = [6, 8, 8, 4, 5, 8, 6, 6, 6]
STATE_NAMES = [
    "idle", "running-right", "running-left", "waving", "jumping",
    "failed", "waiting", "running", "review",
]


def decode_display_name(value):
    if value and "\\u" in value:
        try:
            return value.encode("utf-8").decode("unicode_escape")
        except Exception:
            return value
    return value


def load_rgba(path):
    im = Image.open(path)
    if im.mode != "RGBA":
        im = im.convert("RGBA")
    return im


def has_real_transparency(rgba):
    alpha = np.asarray(rgba)[:, :, 3]
    return float((alpha < 250).mean()) > 0.03


def keep_largest_mask(mask):
    n, labels, stats, _ = cv2.connectedComponentsWithStats(mask.astype(np.uint8), connectivity=8)
    if n <= 1:
        return mask.astype(np.uint8)
    largest = 1 + int(np.argmax(stats[1:, cv2.CC_STAT_AREA]))
    return (labels == largest).astype(np.uint8)


def clean_mask(mask):
    mask = keep_largest_mask(mask)
    kernel = np.ones((5, 5), np.uint8)
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, kernel)
    mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    return mask


def grabcut_mask(rgb, rect):
    h, w = rgb.shape[:2]
    work_scale = min(1.0, 1000.0 / max(h, w))
    small = cv2.resize(rgb, (max(1, round(w * work_scale)), max(1, round(h * work_scale))), interpolation=cv2.INTER_LANCZOS4)
    sh, sw = small.shape[:2]

    if rect:
        x, y, rw, rh = rect
        r = (int(x * work_scale), int(y * work_scale), int((x + rw) * work_scale), int((y + rh) * work_scale))
    else:
        r = (int(sw * 0.05), int(sh * 0.05), int(sw * 0.95), int(sh * 0.95))

    mask = np.zeros((sh, sw), np.uint8)
    bgd = np.zeros((1, 65), np.float64)
    fgd = np.zeros((1, 65), np.float64)
    cv2.grabCut(small, mask, r, bgd, fgd, 5, cv2.GC_INIT_WITH_RECT)
    fg = ((mask == cv2.GC_FGD) | (mask == cv2.GC_PR_FGD)).astype(np.uint8)
    full = cv2.resize(fg, (w, h), interpolation=cv2.INTER_NEAREST)
    return clean_mask(full)


def crop_to_foreground(rgba, mask):
    ys, xs = np.where(mask > 0)
    if len(ys) == 0:
        raise RuntimeError("Foreground segmentation produced an empty mask.")
    y0, y1 = int(ys.min()), int(ys.max())
    x0, x1 = int(xs.min()), int(xs.max())
    pad = max(8, round(max(rgba.width, rgba.height) * 0.015))
    y0 = max(0, y0 - pad)
    x0 = max(0, x0 - pad)
    y1 = min(rgba.height - 1, y1 + pad)
    x1 = min(rgba.width - 1, x1 + pad)
    return rgba.crop((x0, y0, x1 + 1, y1 + 1))


def fit_sprite(spr, max_w=166, max_h=178):
    scale = min(max_w / spr.width, max_h / spr.height)
    return spr.resize(
        (max(1, round(spr.width * scale)), max(1, round(spr.height * scale))),
        Image.LANCZOS,
    )


def place(canvas, img, dx=0, dy=0, angle=0, mirror=False, desat=0.0, brightness=1.0, scale=1.0):
    im = img
    if scale != 1.0:
        im = im.resize((max(1, round(im.width * scale)), max(1, round(im.height * scale))), Image.LANCZOS)
    if mirror:
        im = im.transpose(Image.FLIP_LEFT_RIGHT)
    if angle:
        im = im.rotate(angle, resample=Image.BICUBIC, expand=True)
    if desat > 0:
        im = ImageEnhance.Color(im).enhance(1.0 - desat)
    if brightness != 1.0:
        im = ImageEnhance.Brightness(im).enhance(brightness)
    x = (CELL_W // 2) + dx - im.width // 2
    y = 200 + dy - im.height
    canvas.alpha_composite(im, (x, y))


def cycle(i, n, vals):
    return vals[i % len(vals)]


def state_params(state, i, n):
    if state == 0:
        return dict(dy=cycle(i, n, [0, -1, -2, -1, 0, -1]),
                    scale=cycle(i, n, [1.0, 1.012, 1.02, 1.012, 1.0, 1.008]))
    if state == 1:
        return dict(dx=cycle(i, n, [-10, -5, 0, 6, 10, 6, 0, -5]),
                    dy=cycle(i, n, [-2, -1, 1, -1, -2, -1, 1, -1]),
                    angle=cycle(i, n, [-3, -1, 1, 2, 3, 2, 1, -1]),
                    scale=cycle(i, n, [1.0, 1.01, 1.02, 1.01, 1.0, 1.01, 1.02, 1.01]))
    if state == 2:
        p = state_params(1, i, n)
        p["dx"] = -p["dx"]
        p["mirror"] = True
        return p
    if state == 3:
        return dict(dy=cycle(i, n, [0, -2, 0, -2]),
                    angle=cycle(i, n, [-4, 0, 4, 0]),
                    scale=cycle(i, n, [1.0, 1.015, 1.0, 1.015]))
    if state == 4:
        return dict(dy=cycle(i, n, [0, -6, -14, -8, 0]),
                    scale=cycle(i, n, [1.0, 1.02, 1.04, 1.02, 1.0]))
    if state == 5:
        return dict(dx=cycle(i, n, [0, 2, -2, 2, -2, 0, 1, -1]),
                    dy=cycle(i, n, [0, 0, 0, 0, 0, 1, 1, 1]),
                    desat=0.55, brightness=0.88)
    if state == 6:
        return dict(dy=cycle(i, n, [0, -1, -2, -2, -1, 0]),
                    scale=cycle(i, n, [1.0, 1.008, 1.014, 1.014, 1.008, 1.0]))
    if state == 7:
        return dict(dx=cycle(i, n, [-3, -1, 1, 2, 1, -1]),
                    dy=cycle(i, n, [-2, -1, 0, -1, -2, -1]),
                    angle=cycle(i, n, [-2, 0, 2, 3, 2, 0]),
                    scale=cycle(i, n, [1.0, 1.008, 1.016, 1.02, 1.016, 1.008]))
    return dict(dy=cycle(i, n, [0, -1, -2, -2, -1, 0]),
                angle=cycle(i, n, [-2, 0, 2, 2, 0, -2]),
                scale=cycle(i, n, [1.0, 1.008, 1.016, 1.016, 1.008, 1.0]))


def make_atlas(base):
    atlas = Image.new("RGBA", (ATLAS_W, ATLAS_H), (0, 0, 0, 0))
    for row, count in enumerate(FRAME_COUNTS):
        for col in range(count):
            canvas = Image.new("RGBA", (CELL_W, CELL_H), (0, 0, 0, 0))
            params = state_params(row, col, count)
            place(canvas, base, **params)
            atlas.alpha_composite(canvas, (col * CELL_W, row * CELL_H))
    return atlas


def write_manifest(out_dir, pet_id, display_name, description):
    display_name = decode_display_name(display_name) or pet_id.replace("-", " ").title()
    description = decode_display_name(description) or "A custom Codex desktop pet."
    manifest = {
        "id": pet_id,
        "displayName": display_name,
        "description": description,
        "spritesheetPath": "spritesheet.webp",
    }
    path = out_dir / "pet.json"
    with open(path, "w", encoding="utf-8") as f:
        json.dump(manifest, f, ensure_ascii=True, indent=2)
    return path


def write_previews(base, out_dir, pet_id):
    try:
        font = ImageFont.truetype("arial.ttf", 13)
    except Exception:
        font = ImageFont.load_default()

    frames = []
    for i in range(6):
        canvas = Image.new("RGBA", (CELL_W, CELL_H), (248, 246, 243, 255))
        place(canvas, base, **state_params(0, i, 6))
        frames.append(canvas)
    gif_path = out_dir / f"{pet_id}-idle-preview.gif"
    frames[0].convert("P", palette=Image.Palette.ADAPTIVE).save(
        gif_path,
        save_all=True,
        append_images=[f.convert("P", palette=Image.Palette.ADAPTIVE) for f in frames[1:]],
        duration=140,
        loop=0,
    )

    scale = 0.5
    cw, ch = round(CELL_W * scale), round(CELL_H * scale)
    sheet = Image.new("RGB", (cw * COLS, ch * ROWS + 18), (245, 245, 245))
    draw = ImageDraw.Draw(sheet)
    for row, name in enumerate(STATE_NAMES):
        draw.text((4, row * (ch + 18) + 2), name, fill=(30, 30, 30), font=font)
        for col in range(COLS):
            cell = Image.new("RGBA", (CELL_W, CELL_H), (0, 0, 0, 0))
            if col < FRAME_COUNTS[row]:
                place(cell, base, **state_params(row, col, FRAME_COUNTS[row]))
            cell = cell.resize((cw, ch), Image.LANCZOS)
            bg = Image.new("RGB", (cw, ch), (255, 255, 255))
            bg.paste(cell, mask=cell.getchannel("A"))
            sheet.paste(bg, (col * cw, row * (ch + 18) + 16))
    contact_path = out_dir / f"{pet_id}-contact.png"
    sheet.save(contact_path)
    return gif_path, contact_path


def install_to_codex_home(package_dir, pet_id):
    home = Path(os.environ.get("CODEX_HOME", Path.home() / ".codex"))
    dest = home / "pets" / pet_id
    dest.mkdir(parents=True, exist_ok=True)
    for name in ("pet.json", "spritesheet.webp"):
        shutil.copy2(package_dir / name, dest / name)
    return dest


def parse_rect(raw):
    if not raw:
        return None
    parts = [int(p) for p in raw.split(",")]
    if len(parts) != 4 or any(p < 0 for p in parts):
        raise argparse.ArgumentTypeError("--rect must be x,y,width,height")
    return tuple(parts)


def main():
    parser = argparse.ArgumentParser(description="Build a Codex custom pet from an image.")
    parser.add_argument("--image", required=True, help="Source character image.")
    parser.add_argument("--id", required=True, help="Pet id / folder name, lowercase-hyphen, no spaces.")
    parser.add_argument("--display-name", help="Optional display name; use \\uXXXX escapes for non-ASCII.")
    parser.add_argument("--description", help="Optional one-line description; use \\uXXXX escapes for non-ASCII.")
    parser.add_argument("--output-dir", default=".", help="Where to write the pet package.")
    parser.add_argument("--install", action="store_true", help="Copy package into the Codex pets directory.")
    parser.add_argument("--no-previews", action="store_true", help="Skip preview GIF and contact sheet.")
    parser.add_argument("--rect", type=parse_rect, help="Optional GrabCut rect: x,y,width,height.")
    args = parser.parse_args()

    rgba = load_rgba(args.image)
    if has_real_transparency(rgba):
        mask = np.asarray(rgba)[:, :, 3] > 128
        mask = clean_mask(mask.astype(np.uint8))
    else:
        rgb = np.asarray(rgba.convert("RGB"))
        mask = grabcut_mask(rgb, args.rect)

    spr = crop_to_foreground(rgba, mask)
    base = fit_sprite(spr)
    atlas = make_atlas(base)

    out_dir = Path(args.output_dir) / args.id
    out_dir.mkdir(parents=True, exist_ok=True)
    sprite_path = out_dir / "spritesheet.webp"
    atlas.save(sprite_path, "WEBP", lossless=True, quality=100)
    manifest_path = write_manifest(out_dir, args.id, args.display_name, args.description)

    preview_paths = []
    if not args.no_previews:
        gif_path, contact_path = write_previews(base, out_dir, args.id)
        preview_paths = [str(gif_path), str(contact_path)]

    install_path = None
    if args.install:
        install_path = install_to_codex_home(out_dir, args.id)

    result = {
        "pet_id": args.id,
        "package_dir": str(out_dir),
        "manifest": str(manifest_path),
        "spritesheet": str(sprite_path),
        "previews": preview_paths,
        "install_dir": str(install_path) if install_path else None,
    }
    print(json.dumps(result, ensure_ascii=True, indent=2))


if __name__ == "__main__":
    main()
