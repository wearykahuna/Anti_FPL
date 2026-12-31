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
        "bank_limit": 30, "bank_fines": [{"team": "WWWWWWWWWWWWWWWWWWWW", "bank": 104, "penalty": 25}] * 6,
        "chip_fines": {"teams": 32, "clear": 49, "points": 1575, "rows": [
            {"penalty": p, "chips": c, "teams": 11, "top_team": "Šlong Team Name Here", "top_place": 12}
            for p, c in [(65, ["3xc", "bboost"]), (40, ["bboost"]), (25, ["3xc"])]]},
        "chips": {"played_total": 11, "deadline_gw": 19, "rows": [
            {"chip": c, "label": l, "played": 2, "used": 50, "left": 31, "penalty": p}
            for c, l, p in [("wildcard", "Wildcard", None), ("freehit", "Free Hit", None),
                            ("bboost", "Bench Boost", 40), ("3xc", "Triple Captain", 25)]]}}


def test_every_page_draws_in_every_size(tmp_path):
    saved = pages.render(DATA, tmp_path)   # raises on clipped or overlapping text
    assert len(saved) == 6 + 6 + 4   # X takes four at most


def test_a_single_bank_fine_fits(tmp_path):
    one = {**DATA, "bank_fines": DATA["bank_fines"][:1]}
    assert len(pages.render(one, tmp_path, "bank-fines")) == 3


def test_a_scene_films(tmp_path):
    path = tmp_path / "outro.mp4"
    film.film_scene(("outro", film.outro(DATA, "Subscribe for every gameweek"), film.OUTRO, path))
    assert path.stat().st_size > 10_000
