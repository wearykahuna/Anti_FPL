"""
cups.py — the rules for antifpl's cups, as pure functions.
===========================================================
No database and no API calls here, so every rule can be tested directly.
tasks/run_cups.py reads the data, calls these, and writes the results.

Two formats, run for each competition (overall, each mini league, 2nd Chance):

  Elimination  Each gameweek, everyone still in is ranked on that gameweek's
               score. The highest scores are eliminated. Two teams are left for
               the final in FINAL_GW, and the lower score wins.
  Knockout     A seeded bracket (top seed plays bottom seed). A preliminary
               round cuts an uneven field to a power of two, and the top seeds
               get byes. One gameweek per round, the final in FINAL_GW.

In antifpl the LOWEST score wins, so at every tie-break step lower is better:
  1. anti_gw_pts   2. captain_pts   3. vice_pts   4. total_pens_gw
  5. league position after the previous gameweek   6. team_id
"""

from dataclasses import dataclass
from typing import Iterable, Optional

FIRST_GW = 21            # earliest gameweek any cup can start
FINAL_GW = 38            # every cup's final

COMPETITIONS = ("overall", "mini", "second_chance")
FORMATS      = ("elimination", "knockout")

TIEBREAK_STEPS = ("score", "captain_pts", "vice_pts", "total_pens_gw",
                  "league_position", "team_id")

# A team with no known league position sorts after every team that has one.
NO_POSITION = 10 ** 9


@dataclass(frozen=True)
class Score:
    """One team's gw_scores row for one gameweek, reduced to what cups need."""
    team_id: int
    anti_gw_pts: int
    captain_pts: int = 0
    vice_pts: int = 0
    total_pens_gw: int = 0
    final: bool = True           # False while is_live or is_provisional


class MissingScores(Exception):
    """A result can't be confirmed: some teams have no score, or it isn't final."""
    def __init__(self, gw: int, team_ids: Iterable[int]):
        self.gw = gw
        self.team_ids = sorted(team_ids)
        super().__init__(f"GW{gw}: no final score for team(s) {self.team_ids}")


# ── Schedules ─────────────────────────────────────────────────────────────────

def chop_schedule(n: int, first_gw: int = FIRST_GW, final_gw: int = FINAL_GW):
    """Return (start_gw, {gw: teams_to_eliminate}). The final has 2 teams, no chop.

    Starts as late as it can while eliminating at least one team a week, so a
    small field (19 or fewer for GW21..38) starts later. When the numbers don't
    divide evenly, the bigger chops come first.
    """
    if n < 2:
        raise ValueError("need at least 2 teams")
    start = max(first_gw, final_gw - (n - 2))
    weeks = final_gw - start
    if weeks <= 0:
        return final_gw, {}
    base, extra = divmod(n - 2, weeks)
    return start, {start + i: base + (1 if i < extra else 0) for i in range(weeks)}


def elimination_weeks(n: int, first_gw: int = FIRST_GW, final_gw: int = FINAL_GW) -> list[dict]:
    """The schedule as the page draws it: one entry per gameweek, final included."""
    start, chops = chop_schedule(n, first_gw, final_gw)
    weeks, left = [], n
    for gw in range(start, final_gw + 1):
        chop = chops.get(gw, 0)
        weeks.append({"gw": gw, "left": left, "chop": chop})
        left -= chop
    return weeks


def bracket_order(size: int) -> list[int]:
    """Seed order down the bracket, so seeds 1 and 2 can only meet in the final."""
    order = [1]
    while len(order) < size:
        m = len(order) * 2 + 1
        order = [s for seed in order for s in (seed, m - seed)]
    return order


def knockout_plan(n: int, final_gw: int = FINAL_GW) -> dict:
    """Preliminary ties cut the field to a power of two; the top seeds get byes."""
    if n < 2:
        raise ValueError("need at least 2 teams")
    size = 1 << (n.bit_length() - 1)
    ties = n - size
    rounds = size.bit_length() - 1 + (1 if ties else 0)
    # The winner of prelim (a, b) takes seed a's place in the bracket.
    prelims = [(s, 2 * size + 1 - s) for s in range(size - ties + 1, size + 1)]
    order = bracket_order(size)
    return {
        "entrants": n,
        "size": size,
        "rounds": rounds,
        "start_gw": final_gw - rounds + 1,
        "byes": size - ties if ties else 0,
        "prelims": prelims,
        "first_round": list(zip(order[::2], order[1::2])),
    }


def knockout_field_cap(n: int, weeks_left: int) -> int:
    """Largest field that still fits in weeks_left gameweeks (one round a week).

    Only matters if entries lock late (the field grew past a power of two at
    the last moment): the lowest seeds beyond the cap don't get in.
    """
    return min(n, 2 ** max(0, weeks_left))


def round_name(teams_in_round: int, prelim: bool = False) -> str:
    if prelim:
        return "Preliminary round"
    return {2: "Final", 4: "Semi-finals", 8: "Quarter-finals"}.get(
        teams_in_round, f"Last {teams_in_round}")


def knockout_rounds(plan: dict, final_gw: int = FINAL_GW) -> list[dict]:
    """[{round, gw, name, teams}] in playing order. Round 1 is the prelim if there is one."""
    rounds, r, gw = [], 1, plan["start_gw"]
    if plan["prelims"]:
        rounds.append({"round": r, "gw": gw, "name": round_name(0, prelim=True),
                       "teams": 2 * len(plan["prelims"])})
        r, gw = r + 1, gw + 1
    teams = plan["size"]
    while teams >= 2:
        rounds.append({"round": r, "gw": gw, "name": round_name(teams), "teams": teams})
        r, gw, teams = r + 1, gw + 1, teams // 2
    assert rounds[-1]["gw"] == final_gw
    return rounds


# ── Ranking ───────────────────────────────────────────────────────────────────

def competition_rank(totals: dict[int, float]) -> dict[int, int]:
    """Standard league positions from totals (lowest first, ties share: 1,2,2,4)."""
    ordered = sorted(totals.items(), key=lambda kv: kv[1])
    pos, out = 0, {}
    for i, (tid, total) in enumerate(ordered):
        if i == 0 or total != ordered[i - 1][1]:
            pos = i + 1
        out[tid] = pos
    return out


def seed_order(totals: dict[int, float], team_ids: Iterable[int]) -> list[int]:
    """Teams in seed order: lowest league total first, team_id to split ties.
    Teams with no total go last."""
    return sorted(team_ids, key=lambda t: (totals.get(t) is None,
                                           totals.get(t) or 0, t))


def tie_key(score: Score, league_pos: Optional[int]) -> tuple:
    """Sort key for one gameweek: smaller is better at every step."""
    return (score.anti_gw_pts,
            score.captain_pts or 0,
            score.vice_pts or 0,
            score.total_pens_gw or 0,
            league_pos if league_pos is not None else NO_POSITION,
            score.team_id)


def decided_by(a: tuple, b: tuple) -> str:
    """Name of the first tie-break step at which two tie_keys differ."""
    for step, x, y in zip(TIEBREAK_STEPS, a, b):
        if x != y:
            return step
    return TIEBREAK_STEPS[-1]


def _check_scores(gw: int, team_ids: Iterable[int], scores: dict[int, Score]) -> None:
    missing = [t for t in team_ids if t not in scores or not scores[t].final]
    if missing:
        raise MissingScores(gw, missing)


# ── Elimination ───────────────────────────────────────────────────────────────

def week_chop(alive_n: int, gw: int, chops: dict[int, int], removed_n: int = 0) -> int:
    """How many teams go out this week.

    Normally the planned chop. Teams removed from the competition count as part
    of it; if more were removed than planned, they all still go out, and later
    weeks shrink so the final still has two teams wherever possible.
    """
    if not chops or gw not in chops:
        return removed_n                     # the final, or a week with no chop
    target_after = 2 + sum(c for g, c in chops.items() if g > gw)
    return max(removed_n, alive_n - target_after)


def elimination_week(gw: int, alive: Iterable[int], chops: dict[int, int],
                     scores: dict[int, Score], removed: Iterable[int] = (),
                     league_pos: Optional[dict[int, int]] = None,
                     final_gw: int = FINAL_GW) -> dict:
    """Confirm one elimination gameweek.

    Returns {
      "ranking": team_ids still racing, worst (highest) score first,
      "out":     [{team_id, reason, result_pts, finish_pos}] in finishing order,
      "winner":  team_id or None (only in the final),
      "winner_pts": int or None,
    }
    Raises MissingScores if any team still racing has no final score: never guess.
    """
    alive = list(alive)
    removed_set = set(removed) & set(alive)
    racing = [t for t in alive if t not in removed_set]
    _check_scores(gw, racing, scores)
    pos = league_pos or {}

    # Worst first: highest tie_key.
    ranking = sorted(racing, key=lambda t: tie_key(scores[t], pos.get(t)), reverse=True)
    n_alive = len(alive)
    left_after = n_alive  # finish positions count down from the number still in

    out: list[dict] = []
    # Removed teams go out first and take the lowest finishing places.
    for t in sorted(removed_set):
        out.append({"team_id": t, "reason": "removed", "result_pts": None,
                    "finish_pos": left_after})
        left_after -= 1

    if gw >= final_gw:
        winner = ranking[-1] if ranking else None
        for t in ranking[:-1]:
            out.append({"team_id": t, "reason": "final", "result_pts": scores[t].anti_gw_pts,
                        "finish_pos": left_after})
            left_after -= 1
        return {"ranking": ranking, "out": out, "winner": winner,
                "winner_pts": scores[winner].anti_gw_pts if winner else None}

    chop = week_chop(n_alive, gw, chops, len(removed_set))
    to_chop = max(0, min(chop - len(removed_set), len(ranking) - 1))
    # ranking is worst first, so the worst team takes the lowest place.
    for t in ranking[:to_chop]:
        out.append({"team_id": t, "reason": "eliminated", "result_pts": scores[t].anti_gw_pts,
                    "finish_pos": left_after})
        left_after -= 1

    # One team left before the final (removals emptied the field): it has won.
    winner = ranking[to_chop] if len(ranking) - to_chop == 1 else None
    return {"ranking": ranking, "out": out, "winner": winner,
            "winner_pts": scores[winner].anti_gw_pts if winner else None}


# ── Knockout ──────────────────────────────────────────────────────────────────

def first_fixtures(plan: dict, seeds: list[int], final_gw: int = FINAL_GW) -> list[dict]:
    """Fixtures for round 1: the prelim if there is one, else the first bracket round.

    seeds[0] is seed 1. Each fixture: {round, slot, gw, home_team_id, away_team_id,
    home_seed, away_seed}. Home is always the higher (smaller-numbered) seed.
    """
    if len(seeds) != plan["entrants"]:
        raise ValueError("seed list does not match the plan")
    first = knockout_rounds(plan, final_gw)[0]
    pairs = plan["prelims"] or plan["first_round"]
    return [{"round": 1, "slot": i, "gw": first["gw"], "round_name": first["name"],
             "home_team_id": seeds[a - 1], "away_team_id": seeds[b - 1],
             "home_seed": a, "away_seed": b}
            for i, (a, b) in enumerate(pairs)]


def next_fixtures(plan: dict, seeds: list[int], done: list[dict],
                  final_gw: int = FINAL_GW) -> list[dict]:
    """Fixtures for the round after `done` (that round's confirmed fixtures).

    Returns [] after the final.
    """
    rounds = knockout_rounds(plan, final_gw)
    r = done[0]["round"]
    if r >= len(rounds):
        return []
    nxt = rounds[r]          # rounds is 0-indexed, round numbers start at 1
    winners = {f["slot"]: (f["winner_team_id"],
                           f["home_seed"] if f["winner_team_id"] == f["home_team_id"] else f["away_seed"])
               for f in done}

    if plan["prelims"] and r == 1:
        # Out of the prelim: seed a's place goes to the winner of (a, b).
        by_seed = {s: (seeds[s - 1], s) for s in range(1, plan["size"] + 1)}
        for slot, (a, _b) in enumerate(plan["prelims"]):
            by_seed[a] = winners[slot]
        pairs = [(by_seed[a], by_seed[b]) for a, b in plan["first_round"]]
    else:
        pairs = [(winners[2 * k], winners[2 * k + 1]) for k in range(len(winners) // 2)]

    out = []
    for i, (h, a) in enumerate(pairs):
        if a[1] < h[1]:
            h, a = a, h
        out.append({"round": nxt["round"], "slot": i, "gw": nxt["gw"], "round_name": nxt["name"],
                    "home_team_id": h[0], "away_team_id": a[0],
                    "home_seed": h[1], "away_seed": a[1]})
    return out


def decide_fixture(fx: dict, scores: dict[int, Score], removed: Iterable[int] = (),
                   league_pos: Optional[dict[int, int]] = None) -> dict:
    """Result of one knockout tie: {winner_team_id, loser_team_id, home_pts, away_pts, decided_by}.

    A team removed from the competition gives its opponent a walkover. If both
    were removed, the higher seed goes through (and gives a walkover next round).
    Raises MissingScores when a team that is still playing has no final score.
    """
    h, a = fx["home_team_id"], fx["away_team_id"]
    removed = set(removed)
    pos = league_pos or {}
    pts = lambda t: scores[t].anti_gw_pts if t in scores else None

    if h in removed or a in removed:
        if h in removed and a in removed:
            w = h                                   # home is the higher seed
        else:
            w = a if h in removed else h
        return {"winner_team_id": w, "loser_team_id": a if w == h else h,
                "home_pts": pts(h), "away_pts": pts(a), "decided_by": "walkover"}

    _check_scores(fx["gw"], (h, a), scores)
    kh, ka = tie_key(scores[h], pos.get(h)), tie_key(scores[a], pos.get(a))
    w = h if kh < ka else a
    return {"winner_team_id": w, "loser_team_id": a if w == h else h,
            "home_pts": scores[h].anti_gw_pts, "away_pts": scores[a].anti_gw_pts,
            "decided_by": decided_by(kh, ka)}


def knockout_finish_pos(plan: dict, rnd: dict) -> int:
    """Finishing place shared by everyone knocked out in a round
    (final loser 2, semi-final losers 3, quarter-final losers 5, ...;
    prelim losers come after everyone who reached the bracket)."""
    if plan["prelims"] and rnd["round"] == 1:
        return plan["size"] + 1
    return rnd["teams"] // 2 + 1
