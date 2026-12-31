"""
tasks/enrol_second_chance.py — Build the 2nd Chance entry list.
================================================================
Idempotent and cheap; safe to run on a schedule. Writes only to
`second_chance_entries` (see Backend/sql/second_chance.sql) — it never touches
gw_scores / teams, so it cannot affect the main game or the live loop.

Two sources, in this order:

  1. AUTO  — every team in MAIN_LEAGUE_ID that is not in excluded_teams.txt.
             Main-game teams (teams.eligible = true) reuse their main rows. Late
             joiners who never made the main game (no teams row) are enrolled
             as '2c'. A team tombstoned eligible = false was purged: skipped.
             Only runs BEFORE the GW20 deadline: after it the auto list is
             frozen, so standings can't shift under people mid-competition.
             Costs one FPL API call per late joiner, none for main teams.

  2. JOIN  — every team in JOIN_LEAGUE_ID (open-ended — there is no cutoff GW).
             A team created for GW20 (or earlier) is on-time; any later first
             gameweek (`started_event` on /entry/) makes it a late joiner and
             carries late_gws / late_pen_pts (99 per missed 2nd Chance GW). Joining the league IS the
             override for excluded_teams.txt: a purged team that joins here is
             enrolled. Runs for the whole season.

`scored_in` records where the team's gw_scores live:
  'main' — an ordinary main-game team; its existing rows are reused as-is
  '2c'   — not in the main game (newcomer, late joiner, or purged and
           re-joined); scored by tasks/score_second_chance.py.

Usage:
    python run_task.py enrol_second_chance            # write
    python run_task.py enrol_second_chance --dry-run  # report only
"""

import logging
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import second_chance as sc
from fpl_api import (fetch_all_league_team_ids, fetch_bootstrap,
                     fetch_league_new_entries, fetch_team_info)
from db import DEFAULT_SEASON, load_excluded_team_ids, select_all, upsert

log = logging.getLogger(__name__)

SEASON = DEFAULT_SEASON
TABLE  = "second_chance_entries"


def _event_deadline(bootstrap: dict, gw: int) -> datetime | None:
    for ev in bootstrap.get("events", []):
        if ev.get("id") == gw and ev.get("deadline_time"):
            return datetime.fromisoformat(ev["deadline_time"].replace("Z", "+00:00"))
    return None


def run(dry_run: bool = False) -> int:
    log.info("=" * 60)
    log.info("Enrol 2nd Chance — %s%s", datetime.now().strftime("%Y-%m-%d %H:%M"),
             "  [DRY RUN]" if dry_run else "")
    log.info("=" * 60)

    bootstrap = fetch_bootstrap()
    if not bootstrap:
        log.error("Bootstrap fetch failed.")
        return 1

    now         = datetime.now(timezone.utc)
    start_dl    = _event_deadline(bootstrap, sc.START_GW)
    auto_open   = start_dl is None or now < start_dl
    join_open   = True      # open-ended: late joiners are accepted all season
    log.info("GW%d deadline %s | auto-enrol %s",
             sc.START_GW, start_dl, "OPEN" if auto_open else "FROZEN")
    log.info("Join league: OPEN (no cutoff — %d pts per missed GW)", sc.LATE_PEN_PER_GW)

    existing = {r["team_id"]: r for r in select_all(TABLE, {"season": SEASON})}
    log.info("Existing entries: %d", len(existing))

    excluded  = load_excluded_team_ids()
    main_teams = {t["team_id"]: t for t in select_all("teams", {"season": SEASON})}
    rows: list[dict] = []

    # ── 1. AUTO from the main league ─────────────────────────────────────────
    if auto_open:
        # New entries matter here: someone who joins after the GW19 table update
        # only reaches the standings after GW20, when this list is frozen.
        main_ids = list(dict.fromkeys(fetch_all_league_team_ids(sc.MAIN_LEAGUE_ID)
                                      + fetch_league_new_entries(sc.MAIN_LEAGUE_ID)))
        log.info("Main league %d: %d teams", sc.MAIN_LEAGUE_ID, len(main_ids))
        skipped_excl = skipped_purged = n_late = 0
        for tid in main_ids:
            if tid in existing:
                continue
            if tid in excluded:
                skipped_excl += 1
                continue
            t = main_teams.get(tid)
            if t and not t.get("eligible"):
                skipped_purged += 1
                continue
            if not t:       # joined too late for the main game
                info = fetch_team_info(tid)
                time.sleep(0.3)
                se = (info or {}).get("started_event")
                if not sc.can_join(se):
                    log.warning("  team %d: no usable /entry/ data — will retry next run", tid)
                    continue
                n_late += 1
                rows.append({"season": SEASON, "team_id": tid, "source": "auto",
                             "scored_in": "2c", "started_event": se,
                             "late_gws": sc.late_gws(se),
                             "late_pen_pts": sc.late_penalty(se)})
                continue
            rows.append({"season": SEASON, "team_id": tid, "source": "auto",
                         "scored_in": "main", "started_event": 1,
                         "late_gws": 0, "late_pen_pts": 0})
        log.info("AUTO: +%d new, %d of them not in the main game  (skipped: %d excluded, %d purged)",
                 len(rows), n_late, skipped_excl, skipped_purged)
    else:
        log.info("AUTO: frozen — skipping main-league enrolment.")

    # ── 2. JOIN via the new league ───────────────────────────────────────────
    n_auto = len(rows)
    queued = {r["team_id"] for r in rows}
    if join_open:
        join_ids = fetch_all_league_team_ids(sc.JOIN_LEAGUE_ID)
        log.info("Join league %d: %d teams", sc.JOIN_LEAGUE_ID, len(join_ids))
        too_late = 0
        for tid in join_ids:
            if tid in existing or tid in queued:
                continue
            info = fetch_team_info(tid)
            time.sleep(0.3)
            if not info:
                log.warning("  team %d: /entry/ fetch failed — will retry next run", tid)
                continue
            se = info.get("started_event")
            if not sc.can_join(se):
                too_late += 1
                log.info("  team %d: started_event=%s is outside the season — skipped", tid, se)
                continue
            is_main = (tid in main_teams and main_teams[tid].get("eligible")
                       and tid not in excluded)
            rows.append({"season": SEASON, "team_id": tid, "source": "join",
                         "scored_in": "main" if is_main else "2c",
                         "started_event": se,
                         "late_gws": sc.late_gws(se),
                         "late_pen_pts": sc.late_penalty(se)})
        log.info("JOIN: +%d new  (%d too late)", len(rows) - n_auto, too_late)
    else:
        log.info("JOIN: closed — no more late joiners accepted.")

    n_2c = sum(1 for r in rows if r["scored_in"] == "2c")
    log.info("Total new rows: %d  (%d need their own 2c scoring rows)", len(rows), n_2c)

    if dry_run:
        for r in rows[:25]:
            log.info("  would enrol %s", r)
        return 0
    upsert(TABLE, rows, on_conflict="season,team_id")
    return 0


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO,
                        format="%(asctime)s  %(levelname)-7s  %(message)s",
                        datefmt="%H:%M:%S")
    sys.exit(run(dry_run="--dry-run" in sys.argv))
