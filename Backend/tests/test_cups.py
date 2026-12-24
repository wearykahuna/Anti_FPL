"""
Tests for the cup rules (Backend/cups.py) and the cup task (Backend/tasks/run_cups.py).
No database: the task runs against an in-memory store and a fake data source.

Run from the repo root:
    python -m pytest Backend/tests -q
"""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import cups as C
from tasks.run_cups import CupEngine, MemoryStore


def S(tid, pts, cap=0, vice=0, pens=0, final=True):
    return C.Score(tid, pts, cap, vice, pens, final)


# ── Schedules ─────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("n", range(2, 1025))
def test_chops_always_leave_two_and_knockout_seeds_once(n):
    start, chops = C.chop_schedule(n)
    assert n - sum(chops.values()) == 2
    assert all(c >= 1 for c in chops.values())
    assert start >= C.FIRST_GW and (not chops or max(chops) == C.FINAL_GW - 1)
    # bigger chops first
    vals = [chops[g] for g in sorted(chops)]
    assert vals == sorted(vals, reverse=True)

    plan = C.knockout_plan(n)
    seeds_in_bracket = [s for pair in plan["first_round"] for s in pair]
    assert sorted(seeds_in_bracket) == list(range(1, plan["size"] + 1))
    prelim_seeds = [s for pair in plan["prelims"] for s in pair]
    byes = [s for s in range(1, plan["size"] + 1) if s not in prelim_seeds]
    assert sorted(byes + prelim_seeds) == list(range(1, n + 1))
    assert C.knockout_rounds(plan)[-1]["gw"] == C.FINAL_GW


def test_81_teams_overall():
    start, chops = C.chop_schedule(81)
    assert start == 21
    assert [chops[g] for g in range(21, 32)] == [5] * 11
    assert [chops[g] for g in range(32, 38)] == [4] * 6
    plan = C.knockout_plan(81)
    assert plan["start_gw"] == 32 and plan["byes"] == 47 and len(plan["prelims"]) == 17
    assert plan["prelims"][0] == (48, 81) and plan["prelims"][-1] == (64, 65)
    rounds = C.knockout_rounds(plan)
    assert [r["name"] for r in rounds] == ["Preliminary round", "Last 64", "Last 32",
                                           "Last 16", "Quarter-finals", "Semi-finals", "Final"]
    assert rounds[1]["gw"] == 33


def test_64_teams_no_prelim():
    plan = C.knockout_plan(64)
    assert plan["prelims"] == [] and plan["byes"] == 0 and plan["start_gw"] == 33
    assert C.knockout_rounds(plan)[0]["name"] == "Last 64"
    start, chops = C.chop_schedule(64)
    assert start == 21 and sum(chops.values()) == 62


@pytest.mark.parametrize("n,start", [(10, 30), (19, 21), (20, 21)])
def test_small_fields_start_later(n, start):
    s, chops = C.chop_schedule(n)
    assert s == start
    if n <= 19:
        assert set(chops.values()) == {1}


def test_20_teams_one_double_chop_first():
    _, chops = C.chop_schedule(20)
    assert chops[21] == 2 and all(chops[g] == 1 for g in range(22, 38))


def test_10_team_bracket():
    plan = C.knockout_plan(10)
    assert plan["start_gw"] == 35 and plan["prelims"] == [(7, 10), (8, 9)]
    assert plan["first_round"] == [(1, 8), (4, 5), (2, 7), (3, 6)]
    seeds = list(range(101, 111))                     # team 101 is seed 1
    fx = C.first_fixtures(plan, seeds)
    assert [(f["home_seed"], f["away_seed"]) for f in fx] == [(7, 10), (8, 9)]
    # 10 beats 7, 8 beats 9
    done = [{**fx[0], "winner_team_id": 110}, {**fx[1], "winner_team_id": 108}]
    qf = C.next_fixtures(plan, seeds, done)
    assert [(f["home_team_id"], f["away_team_id"]) for f in qf] == [
        (101, 108), (104, 105), (102, 110), (103, 106)]
    assert qf[0]["round_name"] == "Quarter-finals" and qf[0]["gw"] == 36


def test_elimination_weeks_match_page():
    weeks = C.elimination_weeks(10)
    assert weeks[0] == {"gw": 30, "left": 10, "chop": 1}
    assert weeks[-1] == {"gw": 38, "left": 2, "chop": 0}


# ── Tie-break ─────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("a,b,pos,step", [
    (S(1, 20), S(2, 30), {}, "score"),
    (S(1, 20, cap=2), S(2, 20, cap=6), {}, "captain_pts"),
    (S(1, 20, 2, vice=1), S(2, 20, 2, vice=5), {}, "vice_pts"),
    (S(1, 20, 2, 1, pens=0), S(2, 20, 2, 1, pens=9), {}, "total_pens_gw"),
    (S(1, 20, 2, 1, 9), S(2, 20, 2, 1, 9), {1: 3, 2: 7}, "league_position"),
    (S(1, 20, 2, 1, 9), S(2, 20, 2, 1, 9), {1: 4, 2: 4}, "team_id"),
])
def test_each_tiebreak_step(a, b, pos, step):
    ka, kb = C.tie_key(a, pos.get(1)), C.tie_key(b, pos.get(2))
    assert ka < kb                       # team 1 is better in every case
    assert C.decided_by(ka, kb) == step
    r = C.decide_fixture({"home_team_id": 2, "away_team_id": 1, "gw": 30},
                         {1: a, 2: b}, league_pos=pos)
    assert r["winner_team_id"] == 1 and r["decided_by"] == step


def test_elimination_chops_highest_with_tiebreak():
    scores = {1: S(1, 50), 2: S(2, 40, cap=8), 3: S(3, 40, cap=2), 4: S(4, 10), 5: S(5, 12)}
    res = C.elimination_week(30, [1, 2, 3, 4, 5], {30: 2, 31: 1}, scores)
    assert [o["team_id"] for o in res["out"]] == [1, 2]
    assert [o["finish_pos"] for o in res["out"]] == [5, 4]
    assert res["ranking"][:3] == [1, 2, 3] and res["winner"] is None


def test_competition_rank_shares_ties():
    assert C.competition_rank({1: 10, 2: 12, 3: 12, 4: 15}) == {1: 1, 2: 2, 3: 2, 4: 4}


# ── Missing scores and removed teams ──────────────────────────────────────────

def test_missing_score_holds_week():
    with pytest.raises(C.MissingScores) as e:
        C.elimination_week(30, [1, 2, 3], {30: 1}, {1: S(1, 5), 2: S(2, 9)})
    assert e.value.team_ids == [3]


def test_provisional_score_holds_week():
    with pytest.raises(C.MissingScores):
        C.elimination_week(30, [1, 2, 3], {30: 1},
                           {1: S(1, 5), 2: S(2, 9), 3: S(3, 1, final=False)})


def test_removed_team_counts_as_a_chop():
    scores = {1: S(1, 90), 2: S(2, 20), 3: S(3, 30)}       # 4 removed, no score needed
    res = C.elimination_week(30, [1, 2, 3, 4], {30: 1, 31: 1}, scores, removed=[4])
    assert [(o["team_id"], o["reason"]) for o in res["out"]] == [(4, "removed")]


def test_extra_removals_still_go_out_and_later_weeks_adjust():
    chops = {30: 1, 31: 1}                                   # 4 teams -> 2 for the final
    scores = {1: S(1, 5), 2: S(2, 6)}
    res = C.elimination_week(30, [1, 2, 3, 4], chops, scores, removed=[3, 4])
    assert sorted(o["team_id"] for o in res["out"]) == [3, 4]
    assert C.week_chop(2, 31, chops) == 0                    # nobody else needs to go


def test_removed_team_gives_walkover():
    fx = {"home_team_id": 1, "away_team_id": 2, "gw": 33}
    r = C.decide_fixture(fx, {2: S(2, 80)}, removed=[1])
    assert r["winner_team_id"] == 2 and r["decided_by"] == "walkover"


def test_knockout_missing_score_holds():
    with pytest.raises(C.MissingScores):
        C.decide_fixture({"home_team_id": 1, "away_team_id": 2, "gw": 33}, {1: S(1, 5)})


# ── The task, end to end ──────────────────────────────────────────────────────

class FakeSource:
    """10-team overall league. Team t scores (t * 7 + gw * 3) % 23 each week."""

    def __init__(self, teams=range(1, 11), final_through=20):
        self.teams = list(teams)
        self.final_through = final_through
        self.removed: set[int] = set()
        self.missing: set[tuple] = set()            # (gw, team_id) with no row
        self.overrides: dict[tuple, int] = {}

    def pts(self, t, gw):
        return self.overrides.get((gw, t), (t * 7 + gw * 3) % 23)

    def last_final_gw(self, two_c=False):
        return self.final_through

    def mini_league_ids(self):
        return []

    def pool(self, competition, mini_league_id=None):
        return {t: {"scored_in": "main", "started_event": 1}
                for t in self.teams if t not in self.removed}

    def scores(self, gw, teams):
        return {t: S(t, self.pts(t, gw)) for t in teams if (gw, t) not in self.missing}

    def totals(self, competition, pool, gw):
        return {t: sum(self.pts(t, g) for g in range(1, gw + 1)) for t in pool}

    def team_names(self):
        return {}


def engine(src, store):
    return CupEngine(store, src, "2026/27", competitions=("overall",))


def test_nothing_locks_before_the_gameweek_before_the_start():
    src, store = FakeSource(final_through=28), MemoryStore()
    engine(src, store).run()
    cups = {c["format"]: c for c in store.cups("2026/27")}
    assert cups["elimination"]["status"] == "open"       # 10 teams start GW30, lock after GW29
    assert cups["knockout"]["status"] == "open"


def test_full_season_and_running_twice_changes_nothing():
    src, store = FakeSource(final_through=29), MemoryStore()
    engine(src, store).run()
    elim = next(c for c in store.cups("2026/27") if c["format"] == "elimination")
    assert elim["status"] == "running" and elim["start_gw"] == 30 and elim["entrants"] == 10
    assert elim["last_confirmed_gw"] is None

    for gw in range(30, 39):
        src.final_through = gw
        engine(src, store).run()
        writes = store.writes
        engine(src, store).run()                          # second run: no-op
        assert store.writes == writes, f"second run wrote something at GW{gw}"

    cups = {c["format"]: c for c in store.cups("2026/27")}
    for fmt in ("elimination", "knockout"):
        cup = cups[fmt]
        assert cup["status"] == "finished" and cup["last_confirmed_gw"] == 38
        entries = store.entries(cup["id"])
        assert sum(e["status"] == "winner" for e in entries) == 1
        assert sorted(e["finish_pos"] for e in entries if fmt == "elimination") == (
            list(range(1, 11)) if fmt == "elimination" else [])
        assert next(e for e in entries if e["status"] == "winner")["team_id"] == cup["winner_team_id"]

    ko = cups["knockout"]
    fx = store.fixtures(ko["id"])
    assert len(fx) == 2 + 4 + 2 + 1 and all(f["status"] == "confirmed" for f in fx)


def test_missing_row_holds_then_resumes():
    src, store = FakeSource(final_through=29), MemoryStore()
    engine(src, store).run()
    src.final_through = 30
    src.missing.add((30, 4))
    e = engine(src, store)
    e.run()
    elim = next(c for c in store.cups("2026/27") if c["format"] == "elimination")
    assert elim["last_confirmed_gw"] is None and e.held
    src.missing.clear()
    engine(src, store).run()
    elim = next(c for c in store.cups("2026/27") if c["format"] == "elimination")
    assert elim["last_confirmed_gw"] == 30


def test_removed_team_mid_cup():
    src, store = FakeSource(final_through=29), MemoryStore()
    engine(src, store).run()
    src.removed.add(10)
    src.final_through = 30
    engine(src, store).run()
    elim = next(c for c in store.cups("2026/27") if c["format"] == "elimination")
    out = [e for e in store.entries(elim["id"]) if e["out_gw"] == 30]
    assert [(e["team_id"], e["out_reason"]) for e in out] == [(10, "removed")]


def test_late_score_correction_is_logged_not_applied():
    src, store = FakeSource(final_through=29), MemoryStore()
    engine(src, store).run()
    src.final_through = 30
    engine(src, store).run()
    elim = next(c for c in store.cups("2026/27") if c["format"] == "elimination")
    gone = next(e for e in store.entries(elim["id"]) if e["out_gw"] == 30)
    src.overrides[(30, gone["team_id"])] = 0
    src.final_through = 31
    e = engine(src, store)
    e.run()
    assert any(f"team {gone['team_id']}" in m for m in e.corrections)
    still = next(x for x in store.entries(elim["id"]) if x["team_id"] == gone["team_id"])
    assert still["status"] == "out" and still["result_pts"] == gone["result_pts"]


def test_late_lock_squeezes_schedule():
    """Entries lock late (scores weren't final in time): the chops still fit."""
    src, store = FakeSource(teams=range(1, 21), final_through=25), MemoryStore()
    engine(src, store).run()
    elim = next(c for c in store.cups("2026/27") if c["format"] == "elimination")
    assert elim["start_gw"] == 26
    chops = elim["schedule"]["chops"]
    assert sum(chops.values()) == 18 and min(int(g) for g in chops) == 26
