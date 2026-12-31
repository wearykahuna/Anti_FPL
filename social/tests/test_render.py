"""Really draw the pages, and film one scene, on whatever machine runs the tests."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import film
import pages

NAMES = ["Norton-Cuffy", "Alexander-Arnold", "Šeško", "B.Fernandes", "Calvert-Lewin"]


def group(n, more=0):
    ps = [{"name": NAMES[i], "club": list(pages.KITS)[i], "count": 12 - i, "rank": f"={i + 1}"} for i in range(n)]
    return {"players": ps, "more_tied": more, "tied_on": 13 - n if more else None}


DATA = {"gw": 19, "teams": 81, "mock": True, "captains": group(5), "most_started": group(3, 4),
        "transfers": {"in": group(3, 2), "out": group(3)}, "movers": {"rise": [], "fall": []},
        "chips": {"played_total": 11, "deadline_gw": 19, "rows": [
            {"chip": c, "label": l, "played": 2, "used": 50, "left": 31, "penalty": p}
            for c, l, p in [("wildcard", "Wildcard", None), ("freehit", "Free Hit", None),
                            ("bboost", "Bench Boost", 40), ("3xc", "Triple Captain", 25)]]}}


def test_every_page_draws_in_every_size(tmp_path):
    saved = pages.render(DATA, tmp_path)   # raises on clipped or overlapping text
    assert len(saved) == 4 * len(pages.FORMATS)


def test_a_scene_films(tmp_path):
    path = tmp_path / "outro.mp4"
    film.film_scene(("outro", film.outro(DATA, "Subscribe for every gameweek"), film.OUTRO, path))
    assert path.stat().st_size > 10_000
