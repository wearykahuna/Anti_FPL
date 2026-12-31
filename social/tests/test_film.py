"""Reel timing and sound rules, without filming anything."""

import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import film
import sound


def test_every_page_is_held_for_two_seconds():
    for name in ("captains", "most-started", "transfers", "chips"):
        for parts in range(1, 6):
            assert film.PAGE / film.FPS - (film.cues(name, parts)[-1] + film.LAND) >= 2


def test_soundtrack_fits_the_film_and_never_clips():
    names = ["captains", "most-started", "transfers", "chips"]
    x = sound.soundtrack(names, {n: film.cues(n, 3) for n in names}, film.BEAT, 56 / 30, 5.6, 98 / 30)
    assert abs(len(x) / sound.SR - (56 + 4 * 168 + 98) / 30) < .01
    assert np.isfinite(x).all() and np.abs(x).max() <= .71
