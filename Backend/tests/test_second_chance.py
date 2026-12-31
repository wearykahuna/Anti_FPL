"""2nd Chance: who gets enrolled, and GW20 transfer hits not counting."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import second_chance as sc
from tasks import enrol_second_chance as enrol
from tasks import score_second_chance as score
from tasks.run_cups import DbSource


def bootstrap(deadline):
    return {"events": [{"id": sc.START_GW, "deadline_time": deadline}]}


@pytest.fixture
def league(monkeypatch):
    """1 main, 2 on the blacklist, 3 purged (tombstone), 4 late joiner,
    5 late joiner still in new_entries, 6 already enrolled."""
    tables = {"teams": [{"team_id": 1, "eligible": True}, {"team_id": 3, "eligible": False}],
              enrol.TABLE: [{"team_id": 6}]}
    saved = []
    monkeypatch.setattr(enrol, "select_all", lambda t, f: tables[t])
    monkeypatch.setattr(enrol, "upsert", lambda t, rows, on_conflict: saved.extend(rows))
    monkeypatch.setattr(enrol, "load_excluded_team_ids", lambda: {2})
    monkeypatch.setattr(enrol, "fetch_bootstrap", lambda: bootstrap("2099-01-01T00:00:00Z"))
    monkeypatch.setattr(enrol, "fetch_all_league_team_ids",
                        lambda lid: [1, 2, 3, 4, 6] if lid == sc.MAIN_LEAGUE_ID else [])
    monkeypatch.setattr(enrol, "fetch_league_new_entries", lambda lid: [5, 4])
    monkeypatch.setattr(enrol, "fetch_team_info", lambda t: {"started_event": {4: 6, 5: 20}[t]})
    monkeypatch.setattr(enrol.time, "sleep", lambda s: None)
    return saved


def test_late_joiners_enrolled_purged_teams_are_not(league):
    assert enrol.run() == 0
    assert {r["team_id"]: r["scored_in"] for r in league} == {1: "main", 4: "2c", 5: "2c"}
    assert all(r["late_pen_pts"] == 0 for r in league)


def test_main_league_list_frozen_after_deadline(league, monkeypatch):
    monkeypatch.setattr(enrol, "fetch_bootstrap", lambda: bootstrap("2020-01-01T00:00:00Z"))
    assert enrol.run() == 0
    assert league == []


def test_hits_waived_in_gw20_only():
    row = {"gw": 20, "anti_gw_pts": 50, "hit_pts": 8}
    assert sc.points_in_2c(row) == 42
    assert sc.points_in_2c({**row, "gw": 21}) == 50


def test_cup_seeding_totals_waive_gw20_hits_in_second_chance_only():
    src = DbSource.__new__(DbSource)
    src.season, src.season_2c = "S", "S-2C"
    rows = [{"team_id": 1, "gw": 20, "anti_gw_pts": 50, "hit_pts": 8, "anti_total": 900},
            {"team_id": 1, "gw": 21, "anti_gw_pts": 30, "hit_pts": 4, "anti_total": 930}]
    src._rows = lambda season, a, b: [r for r in rows if a <= r["gw"] <= b]
    pool = {1: {"scored_in": "main"}}
    assert src.totals("second_chance", pool, 21) == {1: 42 + 30}
    assert src.totals("overall", pool, 21) == {1: 930}


@pytest.mark.parametrize("gw,hit", [(20, 0), (21, 8)])
def test_2c_scoring_waives_gw20_hits_but_not_other_penalties(monkeypatch, gw, hit):
    squad = list(range(101, 116))
    picks = {"active_chip": None,
             "entry_history": {"bank": 40, "event_transfers_cost": 8, "event_transfers": 3},
             "picks": [{"element": p, "position": i + 1, "is_captain": i == 9,
                        "is_vice_captain": i == 10, "multiplier": 1} for i, p in enumerate(squad)]}
    types = [1, 2, 2, 2, 2, 3, 3, 3, 3, 4, 4, 1, 2, 3, 4]
    entry = {"team_id": 7, "scored_in": "2c", "started_event": gw}
    saved = {}
    monkeypatch.setattr(score, "select_all",
                        lambda t, f: [entry] if t == score.TABLE else [])
    monkeypatch.setattr(score, "upsert", lambda t, rows, on_conflict: saved.update({t: rows}))
    monkeypatch.setattr(score, "fetch_bootstrap", lambda: {"events": []})
    monkeypatch.setattr(score, "detect_live_gw", lambda b: (gw, None))
    monkeypatch.setattr(score, "build_player_type_map", lambda b: dict(zip(squad, types)))
    monkeypatch.setattr(score, "has_unfinalized_scores", lambda s, g: False)
    # Nobody plays: 11 blanks and a captain/vice no-show.
    monkeypatch.setattr(score, "get_player_scores", lambda s, gw: [])
    monkeypatch.setattr(score, "fetch_team_info", lambda t: {"name": "T"})
    monkeypatch.setattr(score, "fetch_team_history", lambda t: {"chips": []})
    monkeypatch.setattr(score, "fetch_picks", lambda t, g: picks)
    monkeypatch.setattr(score.time, "sleep", lambda s: None)
    assert score.run() == 0
    row = next(r for r in saved["gw_scores"] if r["gw"] == gw)
    assert (row["hit_pts"], row["cvc_pen_pts"], row["bank_pen_pts"], row["inactive_pen_pts"]) == (hit, 15, 25, 99)
    assert row["anti_gw_pts"] == 15 + 25 + 99 + hit
