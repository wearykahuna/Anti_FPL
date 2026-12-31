---
description: Make the gameweek preview images, captions and reels
argument-hint: <gameweek> [--mock]
---

Run `python social/preview.py --gw $ARGUMENTS --wait` from the repo root.

Then look at every image in `social/out/gw<gameweek>/preview/` (or `preview-mock/`)
yourself. Check the text isn't clipped and the numbers match `data.json`.

Reply with the headline numbers, the X post text and links to the folder and reels.
If the run stops on a check, say which one and don't work around it. Never post anything.
