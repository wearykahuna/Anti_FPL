"""
Chip fines at GW19 / GW38 must use the chips teams really played, even when
teams.chips_history is out of date. No database: every read is faked.
"""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from tasks import recalc_gw

SQUAD = list(range(1, 16))


def settle(monkeypatch, gw, history, played):
    """Re-score one team for `gw`. `played` = {gw: chip} from its locked picks."""
    def picks(g):
        return {"team_id": 1, "gw": g, "squad": SQUAD, "captain_id": 10,
                "vice_captain_id": 11, "active_chip": played.get(g, "")}

    saved, reads = [], []

    def select_all(table, filters, select="*"):
        assert table == "team_gw_selections"
        reads.append(filters["gw"])
        return [picks(filters["gw"])]

    types = ["GKP"] + ["DEF"] * 4 + ["MID"] * 4 + ["FWD"] * 2 + ["GKP", "DEF", "MID", "FWD"]
    fakes = {
        "get_players_ref": lambda s: [{"player_id": i, "position": t} for i, t in zip(SQUAD, types)],
        "get_teams": lambda s: [{"team_id": 1, "chips_history": history}],
        "get_selections": lambda s, gw: [picks(gw)],
        "get_player_scores": lambda s, gw: [{"player_id": i, "minutes": 90, "base_pts": 2} for i in SQUAD],
        "get_gw_scores": lambda s, gw: [{"team_id": 1, "fpl_raw_pts": 24, "bank": 0, "anti_total": 100}],
        "select_all": select_all,
        "upsert": lambda table, rows, on_conflict: saved.extend(rows),
        "update_rankings_for_gw": lambda *a, **k: None,
    }
    for name, fake in fakes.items():
        monkeypatch.setattr(recalc_gw, name, fake)
    assert recalc_gw.run(gw, gw) == 0
    return saved[0], reads


@pytest.mark.parametrize("history,played,fine", [
    ([], {13: "bboost", 17: "3xc"}, 0),                                 # stale history: the bug
    ([{"name": "3xc", "event": 7}], {7: "3xc", 12: "bboost"}, 0),       # partly stale
    ([], {19: "bboost"}, 25),                                           # played in GW19 itself
    ([{"name": "bboost", "event": 2}, {"name": "3xc", "event": 3}], {}, 0),   # late joiner
    ([], {5: "wildcard", 8: "freehit"}, 65),                            # really unused
])
def test_gw19_fine(monkeypatch, history, played, fine):
    row, _ = settle(monkeypatch, 19, history, played)
    assert row["chip_pen_pts"] == fine
    assert row["anti_gw_pts"] == 24 + fine


def test_gw38_ignores_first_half_chips(monkeypatch):
    row, reads = settle(monkeypatch, 38, [], {4: "bboost", 6: "3xc", 30: "3xc"})
    assert row["chip_pen_pts"] == 40
    assert min(reads) == 20


def test_other_gameweeks_read_nothing_extra(monkeypatch):
    row, reads = settle(monkeypatch, 18, [], {})
    assert row["chip_pen_pts"] == 0 and reads == []
