"""
tasks/recalc_gw.py — Force re-score one or more finished GWs.
==============================================================
Reads existing picks + player scores from the DB and re-runs the scoring
engine. Useful after a scoring rule change or a failed live run.

Processes GWs in ascending order so cumulative totals chain correctly.
GWs after gw_to are NOT automatically updated — if anti_totals changed,
run recalc_gw again with a wider range to fix downstream cumulative totals.

API calls: 0
"""

import logging
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from db import (
    DEFAULT_SEASON,
    get_gw_scores,
    get_player_scores,
    get_players_ref,
    get_selections,
    get_teams,
    select_all,
    upsert,
)
from scoring import (
    FIRST_HALF_END,
    LAST_GW,
    SECOND_HALF_START,
    calc_fpl_raw,
    score_one_gw_for_team,
)
from tasks.recalc_scores import to_gw_scores_row, update_rankings_for_gw

log = logging.getLogger(__name__)

SEASON       = DEFAULT_SEASON
_POS_TO_TYPE = {"GKP": 1, "DEF": 2, "MID": 3, "FWD": 4}


def chips_played_this_half(gw: int) -> dict[int, list[dict]]:
    """
    {team_id: chips} from the picks locked at each deadline this half, in the
    same shape as teams.chips_history. Empty unless `gw` settles chip fines.

    teams.chips_history alone can't be trusted for the fine. refresh_picks
    updates it once per deadline and never retries a team it missed: in Dec 2026
    27 of 81 teams were out of date and 25 would have been fined at GW19 for
    chips they had played. The locked picks matched FPL for every team.

    One small read per gameweek, not one big one: select_all pages without an
    ORDER BY, so a result over PAGE_SIZE rows could skip some.
    """
    if gw not in (FIRST_HALF_END, LAST_GW):
        return {}
    first = 1 if gw == FIRST_HALF_END else SECOND_HALF_START
    played: dict[int, list[dict]] = {}
    for g in range(first, gw + 1):
        for s in select_all("team_gw_selections", {"season": SEASON, "gw": g},
                            select="team_id,active_chip"):
            if s.get("active_chip"):
                played.setdefault(s["team_id"], []).append({"name": s["active_chip"], "event": g})
    return played


def run(gw_from: int, gw_to: int, recalc_fpl_raw: bool = False) -> int:
    log.info("Recalc GW %d–%d for season %s (recalc_fpl_raw=%s)",
             gw_from, gw_to, SEASON, recalc_fpl_raw)

    players_ref  = get_players_ref(SEASON)
    player_type  = {p["player_id"]: _POS_TO_TYPE.get(p.get("position"), 3) for p in players_ref}

    teams     = get_teams(SEASON)
    team_meta = {t["team_id"]: t for t in teams}
    team_ids  = list(team_meta.keys())

    for gw in range(gw_from, gw_to + 1):
        log.info("── GW %d ──", gw)

        selections = get_selections(SEASON, gw=gw)
        if not selections:
            log.warning("No selections for GW %d — skipping", gw)
            continue
        sel_by_team = {s["team_id"]: s for s in selections}

        player_scores = get_player_scores(SEASON, gw=gw)
        mins_map = {p["player_id"]: p.get("minutes",  0) for p in player_scores}
        pts_map  = {p["player_id"]: p.get("base_pts", 0) for p in player_scores}

        existing_rows    = get_gw_scores(SEASON, gw=gw)
        existing_by_team = {r["team_id"]: r for r in existing_rows}

        prev_gw_rows = get_gw_scores(SEASON, gw=gw - 1) if gw > 1 else []
        prev_totals  = {r["team_id"]: r.get("anti_total", 0) for r in prev_gw_rows}

        played_chips = chips_played_this_half(gw)

        scored_rows: list[dict] = []
        for tid in team_ids:
            sel = sel_by_team.get(tid)
            if not sel:
                continue

            # Both sources: history still covers gameweeks before a late joiner's
            # first stored picks.
            chips_history = (team_meta.get(tid, {}).get("chips_history") or []) + played_chips.get(tid, [])
            existing      = existing_by_team.get(tid, {})

            squad       = sel.get("squad") or []
            captain_id  = sel.get("captain_id")
            vice_id     = sel.get("vice_captain_id")
            active_chip = sel.get("active_chip") or ""
            cap_mult    = 3 if active_chip == "3xc" else 2

            picks_data = {
                "active_chip": active_chip,
                "picks": [
                    {
                        "element":         pid,
                        "position":        i + 1,
                        "is_captain":      pid == captain_id,
                        "is_vice_captain": pid == vice_id,
                        "multiplier":      cap_mult if pid == captain_id else 1,
                    }
                    for i, pid in enumerate(squad)
                ],
            }

            if recalc_fpl_raw:
                fpl_raw = calc_fpl_raw(squad, captain_id, vice_id, active_chip,
                                       pts_map, mins_map, player_type)
            else:
                fpl_raw = existing.get("fpl_raw_pts", 0) or 0

            hist_gw_row = {
                "event":                gw,
                "points":               fpl_raw,
                "event_transfers_cost": existing.get("fpl_xfer_cost", 0) or 0,
                "event_transfers":      existing.get("transfers_gw", 0) or 0,
                # Pass through as-is — see recalc_scores. This is the finalize
            # path, so a fabricated 0 here becomes a permanent wrong record.
            "bank":                 existing.get("bank"),
                "rank":                 existing.get("fpl_gw_rank"),
                "total_points":         existing.get("fpl_total"),
            }

            result = score_one_gw_for_team(
                team_id              = tid,
                gw                   = gw,
                hist_gw              = hist_gw_row,
                picks_data           = picks_data,
                mins                 = mins_map,
                pts                  = pts_map,
                player_type          = player_type,
                chips                = chips_history,
                previous_anti_total  = prev_totals.get(tid, 0),
                gw_finished          = True,
            )
            if result:
                scored_rows.append(to_gw_scores_row(tid, gw, SEASON, result, is_live=False))

        if scored_rows:
            upsert("gw_scores", scored_rows, on_conflict="season,team_id,gw")
            update_rankings_for_gw(SEASON, gw)
            log.info("GW %d: upserted %d rows", gw, len(scored_rows))
        else:
            log.warning("GW %d: nothing to upsert", gw)

    if gw_to < 38:
        log.warning(
            "Cumulative totals for GWs > %d may be stale — "
            "re-run recalc_gw with gw_from=%d gw_to=<last_gw> if scores changed.",
            gw_to, gw_to + 1,
        )

    log.info("recalc_gw complete.")
    return 0


if __name__ == "__main__":
    import argparse
    logging.basicConfig(level=logging.INFO, format="%(asctime)s  %(levelname)-7s  %(message)s", datefmt="%H:%M:%S")
    p = argparse.ArgumentParser()
    p.add_argument("--gw-from",        type=int, required=True)
    p.add_argument("--gw-to",          type=int)
    p.add_argument("--recalc-fpl-raw", action="store_true",
                   help="Recompute fpl_raw from player_gw_scores instead of reading from DB. "
                        "Use after backfill_player_scores to correct stale FPL raw pts.")
    a = p.parse_args()
    sys.exit(run(a.gw_from, a.gw_to or a.gw_from, recalc_fpl_raw=a.recalc_fpl_raw))
