"""Every post must follow the house rules in every kind of week."""

import sys
from itertools import product
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import captions as C

LONG = ["Alexander-Arnold", "Dewsbury-Hall", "Calvert-Lewin", "Norton-Cuffy", "Hudson-Odoi"]


def group(counts, more=0):
    ps = [{"name": n, "club": "ARS", "count": c, "rank": "1"} for n, c in zip(LONG, counts)]
    return {"players": ps, "more_tied": more, "tied_on": counts[-1] if more else None}


def move(before, now, n=1):
    return [{"name": x, "club": "ARS", "before": before, "now": now} for x in LONG[:n]]


CAPS = [group([6, 5, 4]), group([30, 5, 4]), group([5, 5, 4]), group([4, 4, 4], more=6), group([1, 1, 1], more=70)]
MOVES = [{"rise": r, "fall": f} for r, f in
         [([], []), (move(2, 6), []), ([], move(11, 1)), (move(0, 4, 2), move(5, 1, 3)), (move(0, 4, 5), [])]]


SWAPS = [None, {"in": group([12, 9, 8]), "out": group([7, 7, 7], more=2)}]


def week(gw, caps, moves, played, left, swaps=None):
    rows = [{"chip": k, "label": l, "played": 0, "used": 81 - left, "left": left, "penalty": p}
            for k, l, p in [("wildcard", "Wildcard", None), ("bboost", "Bench Boost", 40), ("3xc", "Triple Captain", 25)]]
    return {"gw": gw, "teams": 81, "captains": caps, "most_started": group([35, 28, 27]), "movers": moves,
            "transfers": swaps,
            "chips": {"played_total": played, "deadline_gw": 19 if gw < 20 else 38, "rows": rows}}


@pytest.mark.parametrize("gw", [17, 18, 19, 20, 38])
def test_rules_hold_in_every_kind_of_week(gw):
    for caps, moves, played, left, swaps in product(CAPS, MOVES, (0, 1, 11), (0, 1, 25), SWAPS):
        out = C.build(week(gw, caps, moves, played, left, swaps))   # raises if a rule is broken
        assert C.x_length(out["x"]) <= 280
        assert all(C.emoji_count(line) == 1 for line, _ in out["stories"])
        for text in (out["instagram"], out["x"], out["reel"]):
            assert " 1 captains" not in text and " 1 teams" not in text


def test_x_counts_links_and_emojis_its_own_way():
    assert C.x_length("antifpl.com 😈") == 23 + 1 + 2


def test_deadline_week_leads_with_the_chip():
    assert "Bench Boost" in C.lead(week(19, CAPS[0], MOVES[2], 3, 25))[2]
    assert C.lead(week(18, CAPS[0], MOVES[2], 3, 25))[0] == "swing"
