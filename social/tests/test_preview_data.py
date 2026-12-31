"""Offline tests for the preview numbers. Run: python -m pytest social/tests -q"""

import sys
from collections import Counter
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from preview_data import build, chip_table, movers, podium, transfers
from site_data import CheckFailed

PLAYERS = {i: {"player_id": i, "web_name": f"P{i:02}", "team_short": "ABC"} for i in range(1, 31)}


def pick(team, captain=1, chip="", squad=None):
    return {"team_id": team, "squad": squad or list(range(1, 16)),
            "captain_id": captain, "vice_captain_id": 2, "active_chip": chip}


def raw(**over):
    return {"current_gw": 5,
            "teams": [{"team_id": t, "team_name": f"T{t}"} for t in (1, 2, 3)],
            "players": list(PLAYERS.values()),
            "picks": [pick(1), pick(2), pick(3, captain=3)],
            "recent_picks": [{**pick(t), "gw": 4} for t in (1, 2, 3)],
            "past_chips": [], "money": [{"team_id": t, "gw": g, "bank": 10, "cumulative_standing": t}
                                        for t in (1, 2, 3) for g in (4, 5)], **over}


def test_good_data_passes_and_bench_is_not_started():
    d = build(raw(), 5)
    assert d["teams"] == 3
    assert [p["count"] for p in d["captains"]["players"]] == [2, 1]
    # 11 starters all level: three shown, the other eight reported
    assert d["most_started"]["more_tied"] == 8


@pytest.mark.parametrize("over,retry,text", [
    ({"current_gw": 4}, True, "GW4"),
    ({"current_gw": 6}, False, "GW6"),
    ({"picks": [pick(1)]}, True, "2 of 3"),
    ({"picks": [pick(1), pick(1), pick(2), pick(3)]}, False, "more than one"),
    ({"picks": [pick(1), pick(2), pick(3, captain=None)]}, False, "captain"),
    ({"picks": [pick(1), pick(2), pick(3, captain=30)]}, False, "captain"),
    ({"picks": [pick(1), pick(2), pick(3)]}, False, "identical"),
])
def test_bad_data_stops(over, retry, text):
    with pytest.raises(CheckFailed, match=text) as e:
        build(raw(**over), 5)
    assert e.value.retry is retry


def test_ineligible_teams_are_ignored():
    assert build(raw(picks=raw()["picks"] + [pick(99, captain=9)]), 5)["teams"] == 3


def test_podium_ties():
    five = podium(Counter({1: 6, 2: 5, 3: 4, 4: 4, 5: 4, 6: 1}), PLAYERS, 81)
    assert [p["rank"] for p in five["players"]] == ["1", "2", "=3", "=3", "=3"]
    assert five["more_tied"] == 0
    seven = podium(Counter({1: 6, 2: 5, **{i: 4 for i in range(3, 8)}}), PLAYERS, 81)
    assert len(seven["players"]) == 3
    assert (seven["more_tied"], seven["tied_on"]) == (4, 4)


def test_transfers_ignore_free_hits():
    a, b, loan = list(range(1, 16)), list(range(2, 17)), list(range(16, 31))
    recent = [{**pick(t, squad=a), "gw": 3} for t in (1, 2, 3)]
    recent += [{**pick(1, squad=loan, chip="freehit"), "gw": 4}]     # reverts, so compare with GW3
    now = [pick(1, squad=b), pick(2, squad=b), pick(3, squad=loan, chip="freehit")]
    t = transfers(now, recent, PLAYERS, 3)
    assert [(p["player_id"], p["count"]) for p in t["in"]["players"]] == [(16, 2)]
    assert [(p["player_id"], p["count"]) for p in t["out"]["players"]] == [(1, 2)]
    assert transfers([pick(1, squad=a)], recent, PLAYERS, 3) is None


def test_chips_reset_at_gw20():
    past = [{"team_id": 1, "gw": 19, "active_chip": "bboost"},
            {"team_id": 2, "gw": 20, "active_chip": "bboost"}]
    bb = {r["chip"]: r for r in chip_table([pick(3, chip="bboost")], past, 21, 3)["rows"]}["bboost"]
    assert (bb["played"], bb["used"], bb["left"]) == (1, 2, 1)


def test_bank_fines_only_over_the_limit():
    money = raw()["money"][:4] + [{"team_id": 3, "gw": 5, "bank": 31, "cumulative_standing": 3}]
    money[1]["bank"] = 30
    d = build(raw(money=money), 5)
    assert [(r["team"], r["bank"], r["penalty"]) for r in d["bank_fines"]] == [("T3", 31, 25)]


def test_missing_banks_wait_then_carry_on():
    with pytest.raises(CheckFailed, match="bank") as e:
        build(raw(money=[]), 5, need_banks=True)
    assert e.value.retry
    assert build(raw(money=[]), 5)["banks_unknown"] == 3


def test_chip_fines_only_in_deadline_weeks():
    past = [{"team_id": 1, "gw": 2, "active_chip": "bboost"}, {"team_id": 1, "gw": 3, "active_chip": "3xc"},
            {"team_id": 2, "gw": 3, "active_chip": "3xc"}]
    assert build(raw(past_chips=past), 5)["chip_fines"] is None
    f = build(raw(past_chips=past), 5, mock_as=19)["chip_fines"]
    assert (f["teams"], f["clear"], f["points"]) == (2, 1, 105)
    assert [(r["penalty"], r["teams"], r["top_team"]) for r in f["rows"]] == [(65, 1, "T3"), (40, 1, "T2")]


def test_movers_need_a_swing_of_four():
    m = movers(Counter({1: 1, 2: 6}), Counter({1: 11, 2: 3}), PLAYERS)
    assert m["rise"] == []
    assert (m["fall"][0]["before"], m["fall"][0]["now"]) == (11, 1)
