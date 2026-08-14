---
name: image-to-codex-pet
description: Convert character images, photos, screenshots, mascots, or transparent PNGs into installable Codex desktop pet packages (pet.json + spritesheet.webp) using the official 8x9 sprite atlas contract. Use when a user wants a custom Codex pet from an existing image and does not need AI-generated new poses.
---

# Image To Codex Pet

## Quick Start

1. Ensure dependencies are available:
   ```bash
   python -m pip install pillow numpy opencv-python-headless
   ```
2. Build and install a pet:
   ```bash
   python "<skill_dir>/scripts/build_pet.py" \
     --image /path/to/character.png \
     --id my-pet \
     --display-name "My Pet" \
     --description "A custom pet." \
     --output-dir /path/to/workspace/outputs \
     --install
   ```
3. Ask the user to open Settings > Appearance > Pets, click Refresh custom pets, and select the pet.

## Workflow

- Use `scripts/build_pet.py` for the deterministic pipeline. It segments the subject, fits it into 192x208 cells, builds the 1536x1872 webp atlas with all 9 states, writes pet.json, and optionally installs into `${CODEX_HOME:-$HOME/.codex}/pets/<pet-id>/`.
- Prefer a clean, centered full-body image. A transparent PNG gives the best cutout.
- For images with complex backgrounds, pass `--rect x,y,width,height` to guide GrabCut when automatic segmentation is wrong.
- Use `\uXXXX` escapes in `--display-name` and `--description` for non-ASCII text.
- Add `--no-previews` when only the installable package is needed.
- Keep the output pet folder to exactly `pet.json` and `spritesheet.webp`.

## Contract

See [references/pet-contract.md](references/pet-contract.md) for atlas dimensions, row order, frame counts, package layout, and manifest shape.

## Limitations

This skill creates procedural animations from one source pose (bob, pan, jump, tilt, desaturation). It does not redraw new poses. For waving arms, blinking eyes, running legs, or other genuinely new poses, use the official `hatch-pet` skill with image generation instead.
