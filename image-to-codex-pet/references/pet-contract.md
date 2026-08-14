# Codex Pet Contract

## Sprite Atlas

- Format: PNG or WebP.
- Dimensions: 1536x1872.
- Grid: 8 columns x 9 rows.
- Cell: 192x208.
- Background: transparent.
- Unused cells: fully transparent.

## Row Order and Frame Counts

- row 0: idle, 6 frames
- row 1: running-right, 8 frames
- row 2: running-left, 8 frames
- row 3: waving, 4 frames
- row 4: jumping, 5 frames
- row 5: failed, 8 frames
- row 6: waiting, 6 frames
- row 7: running, 6 frames
- row 8: review, 6 frames

## Package Layout

${CODEX_HOME:-$HOME/.codex}/pets/<pet-id>/
- pet.json
- spritesheet.webp

## Manifest Shape

{
  "id": "pet-id",
  "displayName": "Pet Name",
  "description": "One short sentence.",
  "spritesheetPath": "spritesheet.webp"
}
