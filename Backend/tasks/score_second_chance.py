"""
tasks/score_second_chance.py — Score the 2nd Chance teams that have no main-game rows.
======================================================================================
Teams enrolled with scored_in='2c' (newcomers, and purged teams that re-joined)
are scored here, under their OWN season key  SEASON_2C = "<season>-2C".  Main
teams (scored_in='main') need nothing: their existing gw_scores rows for GW>=20
ARE their 2nd Chance scores.

WHY A SEPARATE SEASON KEY
-------------------------
Several main-game pages read gw_scores / team_gw_selections with no eligibility
filter, and update_rankings_for_gw() ranks every row it finds (see purge_teams).
Rows for these teams under the main season would leak into the main game. Under
SEASON_2C nothing in the main game can see them. Reference data (players,
fixtures, player_gw_scores) is shared and stays under the main season.

WHY IT IS NOT IN THE LIVE LOOP
------------------------------
It runs as its own workflow, so the scheduler tick costs exactly what it did
before. In steady state a run makes 1 bootstrap call and 0 per-team API calls:
picks are stored once per GW, and bank/transfer seeds are locked into the row
the first time it is written (same rule as refresh_picks / finalize_gw).

WHAT IT DOES PER RUN
--------------------
For every 2c entry and every GW in START_GW..last_gw that still needs work
(no row yet, row still flagged is_live / is_provisional, or the GW in progress):
  - late rows : GW START_GW..started_event-1 get a flat LATE_PEN_PER_GW row
                (late_pen_pts), so the penalty shows in the GW-by-GW history
  - real rows : scored with the same scoring.score_gw engine as everyone else
Totals (anti_total) are the running sum from START_GW, late rows included.
GWs before START_GW are never written, so the GW19 chip penalty cannot apply.

Usage:
    python run_task.py score_second_chance
    python run_task.py score_second_chance --team 123456     # one team
    python run_task.py score_second_chance --apply-all       # rescore every GW (corrections)
"""

import logging
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import second_chance as sc
from fpl_api import fetch_bootstrap, fetch_picks, fetch_team_history, fetch_team_info
from db import (DEFAULT_SEASON, get_fixtures, get_player_scores, get_players_ref,
                has_unfinalized_scores, select_all, upsert)
from scoring import (build_player_type_map, calc_fpl_raw, detect_live_gw,
                     score_one_gw_for_team, LAST_GW)
from tasks.score_new_team import build_selection_row, to_gw_scores_row

log = logging.getLogger(__name__)

SEASON    = DEFAULT_SEASON
SEASON_2C = f"{SEASON}-2C"
TABLE     = "second_chance_entries"


def _picks_from_selection(sel: dict) -> dict:
    """Rebuild a picks payload from a stored team_gw_selections row."""
    squad   = sel.get("squad") or []
    chip    = sel.get("active_chip") or ""
    cap_id  = sel.get("captain_id")
    vice_id = sel.get("vice_captain_id")
    mult    = 3 if chip == "3xc" else 2
    return {
        "active_chip": chip,
        "picks": [{"element": pid, "position": i + 1,
                   "is_captain": pid == cap_id, "is_vice_captain": pid == vice_id,
                   "multiplier": mult if pid == cap_id else 1}
                  for i, pid in enumerate(squad)],
    }


def _late_row(team_id: int, gw: int) -> dict:
    """Flat late-join penalty row. Every NOT NULL column gets a safe zero."""
    zero = {"gw": gw, "fpl_raw_pts": 0, "fpl_xfer_cost": 0, "transfers_gw": 0,
            "hit_pts": 0, "inactive_pen_pts": 0, "bank_pen": False, "bank_pen_pts": 0,
            "cvc_pen_pts": 0, "chip_pen_pts": 0, "unused_chips": [],
            "total_pens_gw": sc.LATE_PEN_PER_GW, "anti_gw_pts": sc.LATE_PEN_PER_GW,
            "captain_mult": 1, "active_chip": ""}
    row = to_gw_scores_row(team_id, SEASON_2C, zero, live_gw=None)
    row.update({"late_pen_pts": sc.LATE_PEN_PER_GW,
                "is_live": False, "is_provisional": False})
    return row


def run(only_team: int | None = None, apply_all: bool = False) -> int:
    log.info("=" * 60)
    log.info("Score 2nd Chance (2c teams) — %s", datetime.now().strftime("%Y-%m-%d %H:%M"))
    log.info("=" * 60)

    entries = select_all(TABLE, {"season": SEASON, "scored_in": "2c"})
    if only_team:
        entries = [e for e in entries if e["team_id"] == only_team]
    if not entries:
        log.info("No 2c entries — nothing to do.")
        return 0

    bootstrap = fetch_bootstrap()
    if not bootstrap:
        log.error("Bootstrap fetch failed.")
        return 1
    last_gw, live_gw = detect_live_gw(bootstrap)
    if last_gw < sc.START_GW:
        log.info("Last GW %d < %d — 2nd Chance has not started.", last_gw, sc.START_GW)
        return 0
    player_type = build_player_type_map(bootstrap)
    gws = range(sc.START_GW, last_gw + 1)

    # ── What is stored already ───────────────────────────────────────────────
    ids       = {e["team_id"] for e in entries}
    rows_all  = [r for r in select_all("gw_scores", {"season": SEASON_2C}) if r["team_id"] in ids]
    sels_all  = [r for r in select_all("team_gw_selections", {"season": SEASON_2C}) if r["team_id"] in ids]
    teams_2c  = {t["team_id"]: t for t in select_all("teams", {"season": SEASON_2C})}
    stored    = {}                                   # (team, gw) -> gw_scores row
    for r in rows_all:
        stored[(r["team_id"], r["gw"])] = r
    stored_sel = {(s["team_id"], s["gw"]): s for s in sels_all}

    def needs_work(tid: int, gw: int) -> bool:
        if apply_all or gw == live_gw:
            return True
        r = stored.get((tid, gw))
        return r is None or r.get("is_live") or r.get("is_provisional") or r.get("bank") is None

    # A finished GW is only finalised once the MAIN loop has confirmed its final
    # player scores (finalize_gw), otherwise we would freeze pre-bonus numbers.
    _ready: dict[int, bool] = {}

    def gw_ready_to_finalise(gw: int) -> bool:
        if gw == live_gw:
            return False
        if gw not in _ready:
            _ready[gw] = not has_unfinalized_scores(SEASON, gw)
        return _ready[gw]

    def wanted(e: dict, gw: int) -> bool:
        if gw < int(e["started_event"]):          # before this team existed: late row only
            return False
        if not needs_work(e["team_id"], gw):
            return False
        return (gw == live_gw or gw_ready_to_finalise(gw)
                or stored.get((e["team_id"], gw)) is None)

    todo = {e["team_id"]: [gw for gw in gws if wanted(e, gw)] for e in entries}
    work_gws = sorted({gw for g in todo.values() for gw in g})
    if not work_gws and not any(_missing_late(e, last_gw, stored) for e in entries):
        log.info("Everything up to date (last GW %d).", last_gw)
        return 0
    log.info("%d entries; GWs needing work: %s", len(entries), work_gws)

    # ── Shared reference data (one read per GW needing work) ─────────────────
    mins_by_gw, pts_by_gw = {}, {}
    for gw in work_gws:
        ps = get_player_scores(SEASON, gw=gw)
        mins_by_gw[gw] = {p["player_id"]: p.get("minutes", 0) or 0  for p in ps}
        pts_by_gw[gw]  = {p["player_id"]: p.get("base_pts", 0) or 0 for p in ps}

    finished_players: set[int] = set()
    if live_gw is not None and live_gw in work_gws:
        fx   = get_fixtures(SEASON, gw=live_gw)
        done = {f["fixture_id"] for f in fx if f.get("finished") or f.get("finished_provisional")}
        clubs = ({f["team_h"] for f in fx if f["fixture_id"] in done} |
                 {f["team_a"] for f in fx if f["fixture_id"] in done})
        finished_players = {p["player_id"] for p in get_players_ref(SEASON)
                            if p.get("team_id") in clubs}

    out_teams, out_scores, out_sels = [], [], []

    for e in entries:
        tid  = e["team_id"]
        se   = int(e["started_event"])
        gw_list = todo[tid]
        late_gws = [gw for gw in range(sc.START_GW, min(se - 1, last_gw) + 1)]
        need_late = [gw for gw in late_gws
                     if apply_all or (tid, gw) not in stored]
        if not gw_list and not need_late:
            continue
        log.info("team %d: score GWs %s, late rows %s", tid, gw_list, need_late)

        info = None
        if tid not in teams_2c:
            info = fetch_team_info(tid)
            time.sleep(0.3)
            if not info:
                log.warning("  team %d: /entry/ failed — skipping this run", tid)
                continue

        # Fetch picks only for GWs we have no seed (stored row with bank) for.
        picks_by_gw: dict[int, dict] = {}
        seed_by_gw:  dict[int, dict] = {}
        newly_seeded = False
        for gw in gw_list:
            if gw < se:                       # before this team existed
                continue
            r = stored.get((tid, gw))
            if r is not None and r.get("bank") is not None and not apply_all:
                sel = stored_sel.get((tid, gw))
                if sel:
                    picks_by_gw[gw] = _picks_from_selection(sel)
                    continue
            data = fetch_picks(tid, gw)
            time.sleep(0.3)
            if not data:
                log.warning("  team %d GW%d: no picks yet", tid, gw)
                continue
            picks_by_gw[gw] = data
            seed_by_gw[gw]  = data.get("entry_history") or {}
            newly_seeded = True
            s = build_selection_row(tid, gw, SEASON_2C, data, is_live=(gw == live_gw))
            if s:
                out_sels.append(s)

        # Chips come from /history/ — only refetch when something is new, or
        # at the GW38 final pass (second-half unused-chip penalty).
        chips = (teams_2c.get(tid) or {}).get("chips_history")
        if chips is None or newly_seeded or (LAST_GW in gw_list and live_gw != LAST_GW):
            hist = fetch_team_history(tid)
            time.sleep(0.3)
            if hist:
                chips = hist.get("chips", [])
        chips = chips or []

        # Running total across ALL this team's rows in GW order, rescored or not.
        new_scored: dict[int, dict] = {}
        for gw in sorted(set(gw_list)):
            picks = picks_by_gw.get(gw)
            if not picks:
                continue
            seed = seed_by_gw.get(gw)
            r    = stored.get((tid, gw))
            if seed is None and r is not None and r.get("bank") is not None:
                seed = {"bank": r["bank"], "event_transfers_cost": r.get("fpl_xfer_cost"),
                        "event_transfers": r.get("transfers_gw"), "rank": r.get("fpl_gw_rank"),
                        "total_points": r.get("fpl_total"), "value": r.get("team_value")}
            seed = seed or {}
            squad   = [p["element"] for p in sorted(picks["picks"], key=lambda p: p["position"])]
            cap     = next((p["element"] for p in picks["picks"] if p.get("is_captain")), None)
            vice    = next((p["element"] for p in picks["picks"] if p.get("is_vice_captain")), None)
            chip    = (picks.get("active_chip") or "").lower()
            mins, pts = mins_by_gw[gw], pts_by_gw[gw]
            is_live_gw = (gw == live_gw)
            fin = finished_players if is_live_gw else None
            raw = calc_fpl_raw(squad, cap, vice, chip, pts, mins, player_type,
                               finished_players=fin)
            hist_gw = {"event": gw, "points": raw,
                       # GW20 hits don't count in 2nd Chance (see second_chance.py)
                       "event_transfers_cost": 0 if gw == sc.START_GW
                                               else seed.get("event_transfers_cost", 0) or 0,
                       "event_transfers":      seed.get("event_transfers", 0) or 0,
                       "bank":                 seed.get("bank"),
                       "rank":                 seed.get("rank"),
                       "total_points":         seed.get("total_points")}
            scored = score_one_gw_for_team(
                team_id=tid, gw=gw, hist_gw=hist_gw, picks_data=picks,
                mins=mins, pts=pts, player_type=player_type, chips=chips,
                previous_anti_total=0, gw_finished=not is_live_gw,
                finished_players=fin)
            row = to_gw_scores_row(tid, SEASON_2C, scored, live_gw)
            row["is_provisional"] = bool(is_live_gw and squad and
                                         all(p in finished_players for p in squad))
            row["team_value"]  = seed.get("value", (r or {}).get("team_value"))
            row["in_the_bank"] = seed.get("bank",  (r or {}).get("in_the_bank"))
            new_scored[gw] = row

        late_rows = {gw: _late_row(tid, gw) for gw in need_late}
        merged: dict[int, int] = {}                # gw -> anti_gw_pts
        for gw in range(sc.START_GW, last_gw + 1):
            if gw in new_scored:   merged[gw] = new_scored[gw]["anti_gw_pts"]
            elif gw in late_rows:  merged[gw] = late_rows[gw]["anti_gw_pts"]
            elif (tid, gw) in stored: merged[gw] = stored[(tid, gw)].get("anti_gw_pts") or 0
        running = 0
        for gw in sorted(merged):
            running += merged[gw]
            if gw in new_scored:   new_scored[gw]["anti_total"] = running
            elif gw in late_rows:  late_rows[gw]["anti_total"] = running

        out_scores.extend(new_scored.values())
        out_scores.extend(late_rows.values())

        t = (info or {})
        base = teams_2c.get(tid) or {}
        out_teams.append({
            "team_id":        tid, "season": SEASON_2C,
            "manager":        base.get("manager") or f"{t.get('player_first_name','')} {t.get('player_last_name','')}".strip(),
            "team_name":      base.get("team_name") or t.get("name", f"Team {tid}"),
            "fpl_joined_at":  base.get("fpl_joined_at") or t.get("joined_time"),
            "anti_joined_at": base.get("anti_joined_at") or datetime.now(timezone.utc).isoformat(),
            "eligible":       True,
            "chips_history":  chips,
        })

    log.info("Upserting %d teams, %d gw_scores, %d selections...",
             len(out_teams), len(out_scores), len(out_sels))
    upsert("teams",              out_teams,  on_conflict="team_id,season")   # FK parent first
    upsert("team_gw_selections", out_sels,   on_conflict="season,team_id,gw")
    upsert("gw_scores",          out_scores, on_conflict="season,team_id,gw")
    return 0


def _missing_late(e: dict, last_gw: int, stored: dict) -> bool:
    se = int(e["started_event"])
    return any((e["team_id"], gw) not in stored
               for gw in range(sc.START_GW, min(se - 1, last_gw) + 1))


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO,
                        format="%(asctime)s  %(levelname)-7s  %(message)s",
                        datefmt="%H:%M:%S")
    sys.exit(run())
