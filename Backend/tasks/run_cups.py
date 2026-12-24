"""
tasks/run_cups.py — Lock cup entries when due, then confirm cup results.
=========================================================================
The rules live in cups.py (pure functions). This task feeds them data and
saves what they decide into three tables (docs/sql/cups.sql):

  cups          one row per cup: competition, format, schedule, status
  cup_entries   who is in each cup, their seed, when and how they went out
  cup_fixtures  knockout ties: both teams, both scores, winner, tie-break used

WHEN IT RUNS
------------
As the last step of second_chance.yml (cron-job.org, every 5 min in match
windows, every 30-60 min otherwise). NEVER in the live loop. It is safe to run
any number of times: each run picks up where the last one stopped, and a run
with nothing to do costs a few small reads.

WHAT ONE RUN DOES
-----------------
For each cup (overall, every mini league of the season, 2nd Chance; each as
elimination and knockout):
  1. Not locked yet: once the gameweek before the cup's first gameweek is
     final, save the entries and seeds (and, for a knockout, the first
     fixtures). The field size decides the start, so it is worked out from the
     real entry count at that moment, never hard-coded.
  2. Running: confirm every finished gameweek not yet confirmed, in order.
     A gameweek only counts once every team's gw_scores row for it has
     is_live = false and is_provisional = false (for 2nd Chance, in both
     season keys). A team with no score holds the result: nothing is guessed.
  3. A score corrected after its result was confirmed is logged as a warning.
     The result is never changed automatically.

Usage:
    python run_task.py cups                       # the real thing
    python run_task.py cups --dry-run             # read real data, write nothing
    python run_task.py cups --dry-run --first-gw 6 --final-gw 16 --competitions overall,mini
                                                  # replay finished gameweeks as a test
"""

import logging
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import cups as C
import second_chance as sc

log = logging.getLogger(__name__)

KNOCKOUT_MAX_ROUNDS = 10        # 1,024 teams; no knockout can lock before FINAL_GW - 10


class TablesMissing(Exception):
    """The cup tables haven't been created yet (docs/sql/cups.sql)."""


# ── Storage: the cup tables, or an in-memory copy for dry runs and tests ──────

class MemoryStore:
    def __init__(self):
        self._cups: dict[int, dict] = {}
        self._entries: dict[tuple, dict] = {}
        self._fixtures: dict[tuple, dict] = {}
        self.writes = 0

    def cups(self, season: str) -> list[dict]:
        return [dict(c) for c in self._cups.values() if c["season"] == season]

    def create_cup(self, row: dict) -> dict:
        cid = len(self._cups) + 1
        self._cups[cid] = {"id": cid, "status": "open", "start_gw": None, "lock_gw": None,
                           "entrants": None, "schedule": None, "last_confirmed_gw": None,
                           "winner_team_id": None, "locked_at": None, **row}
        self.writes += 1
        return dict(self._cups[cid])

    def update_cup(self, cup_id: int, patch: dict) -> None:
        self._cups[cup_id].update(patch)
        self.writes += 1

    def entries(self, cup_id: int) -> list[dict]:
        return [dict(e) for (c, _), e in self._entries.items() if c == cup_id]

    def put_entries(self, rows: list[dict]) -> None:
        for r in rows:
            self._entries[(r["cup_id"], r["team_id"])] = dict(r)
        self.writes += bool(rows)

    def fixtures(self, cup_id: int) -> list[dict]:
        return [dict(f) for (c, _, _), f in self._fixtures.items() if c == cup_id]

    def put_fixtures(self, rows: list[dict]) -> None:
        for r in rows:
            self._fixtures[(r["cup_id"], r["round"], r["slot"])] = dict(r)
        self.writes += bool(rows)


class DbStore:
    """The real tables. Writes need the service role key (the tables have no
    public write policy)."""
    ENTRY_COLS = ("cup_id", "team_id", "seed", "status", "out_gw", "out_reason",
                  "result_pts", "finish_pos")
    FIXTURE_COLS = ("cup_id", "round", "round_name", "gw", "slot", "home_team_id",
                    "away_team_id", "home_seed", "away_seed", "home_pts", "away_pts",
                    "winner_team_id", "decided_by", "status")

    def __init__(self):
        from db import get_client, select_all, upsert
        self._sb, self._select_all, self._upsert = get_client(), select_all, upsert

    def cups(self, season: str) -> list[dict]:
        from postgrest.exceptions import APIError
        try:
            return self._select_all("cups", {"season": season})
        except APIError as e:
            msg = str(e)
            if (getattr(e, "code", None) in ("PGRST205", "42P01")
                    or "Could not find the table" in msg or "does not exist" in msg):
                raise TablesMissing() from e
            raise

    def create_cup(self, row: dict) -> dict:
        return self._sb.from_("cups").insert(row).execute().data[0]

    def update_cup(self, cup_id: int, patch: dict) -> None:
        patch = {**patch, "updated_at": datetime.now(timezone.utc).isoformat()}
        self._sb.from_("cups").update(patch).eq("id", cup_id).execute()

    def entries(self, cup_id: int) -> list[dict]:
        return self._select_all("cup_entries", {"cup_id": cup_id})

    def put_entries(self, rows: list[dict]) -> None:
        now = datetime.now(timezone.utc).isoformat()
        self._upsert("cup_entries",
                     [{**{k: r.get(k) for k in self.ENTRY_COLS}, "updated_at": now} for r in rows],
                     on_conflict="cup_id,team_id")

    def fixtures(self, cup_id: int) -> list[dict]:
        return self._select_all("cup_fixtures", {"cup_id": cup_id})

    def put_fixtures(self, rows: list[dict]) -> None:
        now = datetime.now(timezone.utc).isoformat()
        self._upsert("cup_fixtures",
                     [{**{k: r.get(k) for k in self.FIXTURE_COLS}, "updated_at": now} for r in rows],
                     on_conflict="cup_id,round,slot")


# ── Data: who is in each competition, and their scores ───────────────────────

class DbSource:
    """Reads the game data. Cached per run, so each query happens at most once."""

    def __init__(self, season: str):
        from db import get_client, has_unfinalized_scores, select_all
        self.season, self.season_2c = season, f"{season}-2C"
        self._sb, self._select_all, self._unfinal = get_client(), select_all, has_unfinalized_scores
        self._cache: dict = {}
        self.as_of: Optional[int] = None       # replay: pretend only GWs up to here are final

    def _memo(self, key, fn):
        if key not in self._cache:
            self._cache[key] = fn()
        return self._cache[key]

    def last_final_gw(self, two_c: bool = False) -> int:
        """Highest gameweek that FPL has finished AND whose scores are final."""
        def calc():
            gws = sorted((g["gw"] for g in self._select_all("gameweeks", {"season": self.season})
                          if g.get("is_finished")), reverse=True)
            for g in gws[:3]:   # normally the first one; a GW awaiting finalize_gw is skipped
                if self._unfinal(self.season, g):
                    continue
                if two_c and self._unfinal(self.season_2c, g):
                    continue
                return g
            return 0
        f = self._memo(("final", two_c), calc)
        return f if self.as_of is None else min(f, self.as_of)

    def mini_league_ids(self) -> list[int]:
        return self._memo("minis", lambda: sorted(
            r["id"] for r in self._select_all("mini_leagues", {"season": self.season}, select="id")))

    def _eligible(self) -> set[int]:
        return self._memo("eligible", lambda: {
            r["team_id"] for r in self._select_all(
                "teams", {"season": self.season, "eligible": True}, select="team_id")})

    def pool(self, competition: str, mini_league_id: Optional[int] = None) -> dict[int, dict]:
        """{team_id: {"scored_in": "main"|"2c", "started_event": int|None}}"""
        def calc():
            if competition == "overall":
                return {t: {"scored_in": "main", "started_event": None} for t in self._eligible()}
            if competition == "mini":
                members = self._select_all("mini_league_members", {"mini_league_id": mini_league_id},
                                           select="team_id")
                elig = self._eligible()
                return {r["team_id"]: {"scored_in": "main", "started_event": None}
                        for r in members if r["team_id"] in elig}
            rows = self._select_all("second_chance_entries", {"season": self.season},
                                    select="team_id,scored_in,started_event")
            return {r["team_id"]: {"scored_in": r["scored_in"], "started_event": r["started_event"]}
                    for r in rows}
        return self._memo(("pool", competition, mini_league_id), calc)

    def _gw_rows(self, season: str, gw_from: int, gw_to: int, select: str) -> list[dict]:
        rows, start = [], 0
        while True:
            batch = (self._sb.from_("gw_scores").select(select)
                     .eq("season", season).gte("gw", gw_from).lte("gw", gw_to)
                     .order("id").range(start, start + 999).execute().data or [])
            rows.extend(batch)
            if len(batch) < 1000:
                return rows
            start += 1000

    def _rows(self, season: str, gw_from: int, gw_to: int) -> list[dict]:
        return self._memo(("rows", season, gw_from, gw_to), lambda: self._gw_rows(
            season, gw_from, gw_to,
            "team_id,gw,anti_gw_pts,anti_total,captain_pts,vice_pts,total_pens_gw,is_live,is_provisional"))

    def scores(self, gw: int, teams: dict[int, str]) -> dict[int, C.Score]:
        """{team_id: Score} for the teams given ({team_id: scored_in}). Teams with no
        row, or no score yet, are left out."""
        out = {}
        for season, want in ((self.season, "main"), (self.season_2c, "2c")):
            ids = {t for t, s in teams.items() if s == want}
            if not ids:
                continue
            for r in self._rows(season, gw, gw):
                if r["team_id"] in ids and r.get("anti_gw_pts") is not None:
                    out[r["team_id"]] = C.Score(
                        team_id=r["team_id"], anti_gw_pts=r["anti_gw_pts"],
                        captain_pts=r.get("captain_pts") or 0, vice_pts=r.get("vice_pts") or 0,
                        total_pens_gw=r.get("total_pens_gw") or 0,
                        final=not (r.get("is_live") or r.get("is_provisional")))
        return out

    def totals(self, competition: str, pool: dict[int, dict], gw: int) -> dict[int, int]:
        """League totals after `gw` for the teams in `pool` (lower is better)."""
        if gw < 1:
            return {}
        if competition != "second_chance":
            return {r["team_id"]: r["anti_total"] for r in self._rows(self.season, gw, gw)
                    if r["team_id"] in pool and r.get("anti_total") is not None}
        if gw < sc.START_GW:
            return {}
        out: dict[int, int] = {}
        for season, want in ((self.season, "main"), (self.season_2c, "2c")):
            ids = {t for t, i in pool.items() if i["scored_in"] == want}
            for r in self._rows(season, sc.START_GW, gw) if ids else []:
                if r["team_id"] in ids:
                    out[r["team_id"]] = out.get(r["team_id"], 0) + (r.get("anti_gw_pts") or 0)
        return out

    def team_names(self) -> dict[int, str]:
        return self._memo("names", lambda: {
            r["team_id"]: r.get("team_name") or str(r["team_id"])
            for s in (self.season, self.season_2c)
            for r in self._select_all("teams", {"season": s}, select="team_id,team_name")})


# ── The engine ────────────────────────────────────────────────────────────────

class CupEngine:
    def __init__(self, store, source, season: str,
                 first_gw: int = C.FIRST_GW, final_gw: int = C.FINAL_GW,
                 competitions=C.COMPETITIONS):
        self.store, self.src, self.season = store, source, season
        self.first_gw, self.final_gw = first_gw, final_gw
        self.competitions = tuple(competitions)
        self.held: list[str] = []              # results waiting on a missing score
        self.corrections: list[str] = []       # confirmed results whose score has since changed

    # -- setup --

    def _wanted(self) -> list[tuple]:
        out = []
        for comp in self.competitions:
            if comp == "mini":
                out += [("mini", ml) for ml in self.src.mini_league_ids()]
            elif comp == "second_chance":
                if self.src.pool("second_chance"):
                    out.append(("second_chance", None))
            else:
                out.append((comp, None))
        return [(comp, ml, fmt) for comp, ml in out for fmt in C.FORMATS]

    def _ensure_cups(self) -> list[dict]:
        have = {(c["competition"], c.get("mini_league_id"), c["format"]): c
                for c in self.store.cups(self.season)}
        for comp, ml, fmt in self._wanted():
            if (comp, ml, fmt) not in have:
                have[(comp, ml, fmt)] = self.store.create_cup({
                    "season": self.season, "competition": comp, "mini_league_id": ml,
                    "format": fmt, "final_gw": self.final_gw})
                log.info("Created cup: %s", self._label(have[(comp, ml, fmt)]))
        return [c for c in have.values() if c["competition"] in self.competitions]

    @staticmethod
    def _label(cup: dict) -> str:
        ml = f" #{cup['mini_league_id']}" if cup.get("mini_league_id") else ""
        return f"{cup['competition']}{ml} {cup['format']}"

    def _final_gw_for(self, cup: dict) -> int:
        f = self.src.last_final_gw(two_c=cup["competition"] == "second_chance")
        return min(f, cup.get("final_gw") or self.final_gw)

    def _pool(self, cup: dict, for_entry: bool = False) -> dict[int, dict]:
        pool = self.src.pool(cup["competition"], cup.get("mini_league_id"))
        if for_entry and cup["competition"] == "second_chance" and cup["format"] == "elimination":
            # Teams created for the cup's first gameweek or earlier can enter.
            pool = {t: i for t, i in pool.items()
                    if i.get("started_event") is not None and i["started_event"] <= self.first_gw}
        return pool

    # -- run --

    def run(self) -> int:
        for cup in sorted(self._ensure_cups(), key=lambda c: c["id"]):
            if cup["status"] == "open":
                cup = self._maybe_lock(cup)
            if cup["status"] == "running":
                self._advance(cup)
        return 0

    # -- locking --

    def _maybe_lock(self, cup: dict) -> dict:
        final_gw = cup.get("final_gw") or self.final_gw
        F = self._final_gw_for(cup)
        earliest = (self.first_gw - 1 if cup["format"] == "elimination"
                    else final_gw - KNOCKOUT_MAX_ROUNDS)
        if F < earliest:
            return cup

        pool = self._pool(cup, for_entry=True)
        n = len(pool)
        if n < 2:
            if F >= final_gw - 1:
                log.warning("%s: only %d team(s), cancelled.", self._label(cup), n)
                self.store.update_cup(cup["id"], {"status": "cancelled", "entrants": n})
                cup = {**cup, "status": "cancelled"}
            return cup

        if cup["format"] == "elimination":
            start, _ = C.chop_schedule(n, self.first_gw, final_gw)
            if F < start - 1:
                return cup
            # Normally F == start - 1. If entries are locking late (F >= start),
            # squeeze the chops into the gameweeks that are left.
            first = self.first_gw if F < start else F + 1
            if first > final_gw:
                return cup
            start, chops = C.chop_schedule(n, first, final_gw)
            seeds_gw, cap = min(start - 1, F), n
            weeks = C.elimination_weeks(n, start, final_gw)
            schedule = {"chops": {str(g): c for g, c in chops.items()}, "weeks": weeks}
        else:
            plan = C.knockout_plan(n, final_gw)
            if F < plan["start_gw"] - 1:
                return cup
            cap = n
            if F >= plan["start_gw"]:              # locking late: fewer rounds fit
                cap = C.knockout_field_cap(n, final_gw - F)
                if cap < 2:
                    return cup
                plan = C.knockout_plan(cap, final_gw)
            start, seeds_gw = plan["start_gw"], min(plan["start_gw"] - 1, F)
            schedule = {"plan": {**plan, "prelims": [list(p) for p in plan["prelims"]],
                                 "first_round": [list(p) for p in plan["first_round"]]},
                        "rounds": C.knockout_rounds(plan, final_gw)}

        totals = self.src.totals(cup["competition"], pool, seeds_gw)
        seeds = C.seed_order(totals, pool)[:cap]
        if cap < n:
            log.warning("%s: locked late, only the top %d of %d teams fit.", self._label(cup), cap, n)

        self.store.put_entries([{"cup_id": cup["id"], "team_id": t, "seed": i + 1, "status": "alive",
                                 "out_gw": None, "out_reason": None, "result_pts": None,
                                 "finish_pos": None} for i, t in enumerate(seeds)])
        if cup["format"] == "knockout":
            self.store.put_fixtures([{**fx, "cup_id": cup["id"], "home_pts": None, "away_pts": None,
                                      "winner_team_id": None, "decided_by": None, "status": "scheduled"}
                                     for fx in C.first_fixtures(schedule["plan"], seeds, final_gw)])
        patch = {"status": "running", "start_gw": start, "lock_gw": seeds_gw, "entrants": len(seeds),
                 "schedule": schedule, "locked_at": datetime.now(timezone.utc).isoformat()}
        self.store.update_cup(cup["id"], patch)
        log.info("%s: entries locked after GW%d — %d teams, starts GW%d.",
                 self._label(cup), seeds_gw, len(seeds), start)
        return {**cup, **patch}

    # -- results --

    def _advance(self, cup: dict) -> None:
        final_gw = cup.get("final_gw") or self.final_gw
        F = self._final_gw_for(cup)
        gw = (cup.get("last_confirmed_gw") or cup["start_gw"] - 1) + 1
        while gw <= min(F, final_gw) and cup["status"] == "running":
            confirm = self._confirm_elimination if cup["format"] == "elimination" else self._confirm_knockout
            patch = confirm(cup, gw)
            if patch is None:
                return                             # held: try again next run
            patch["last_confirmed_gw"] = gw
            self.store.update_cup(cup["id"], patch)
            cup = {**cup, **patch}
            gw += 1

    def _context(self, cup: dict, gw: int, team_ids) -> tuple:
        """(scores, removed, league positions) for these teams in this gameweek."""
        now = self._pool(cup)
        removed = {t for t in team_ids if t not in now}
        playing = {t: now[t]["scored_in"] for t in team_ids if t in now}
        scores = self.src.scores(gw, playing)
        league_pos = C.competition_rank(self.src.totals(cup["competition"], now, gw - 1))
        return scores, removed, league_pos

    def _hold(self, cup: dict, e: C.MissingScores) -> None:
        msg = f"{self._label(cup)}: GW{e.gw} held, no final score for {e.team_ids}"
        log.warning(msg)
        self.held.append(msg)

    def _confirm_elimination(self, cup: dict, gw: int) -> Optional[dict]:
        entries = {e["team_id"]: e for e in self.store.entries(cup["id"])}
        alive = sorted(t for t, e in entries.items() if e["status"] == "alive")
        scores, removed, league_pos = self._context(cup, gw, alive)
        chops = {int(g): c for g, c in (cup["schedule"] or {}).get("chops", {}).items()}
        try:
            res = C.elimination_week(gw, alive, chops, scores, removed, league_pos,
                                     cup.get("final_gw") or self.final_gw)
        except C.MissingScores as e:
            self._hold(cup, e)
            return None

        self._check_corrections(cup, entries, gw)
        changed = []
        for o in res["out"]:
            changed.append({**entries[o["team_id"]], "status": "out", "out_gw": gw,
                            "out_reason": o["reason"], "result_pts": o["result_pts"],
                            "finish_pos": o["finish_pos"]})
        patch: dict = {}
        if res["winner"] is not None or gw >= (cup.get("final_gw") or self.final_gw):
            w = res["winner"]
            if w is not None:
                changed.append({**entries[w], "status": "winner", "out_gw": None, "out_reason": None,
                                "result_pts": res["winner_pts"], "finish_pos": 1})
            patch.update({"status": "finished", "winner_team_id": w})
        self.store.put_entries(changed)
        names = ", ".join(f"{o['team_id']} ({o['result_pts']})" for o in res["out"])
        log.info("%s: GW%d confirmed — out: %s%s", self._label(cup), gw, names or "nobody",
                 f"; winner {res['winner']}" if res["winner"] else "")
        return patch

    def _confirm_knockout(self, cup: dict, gw: int) -> Optional[dict]:
        plan = cup["schedule"]["plan"]
        final_gw = cup.get("final_gw") or self.final_gw
        rnd = next((r for r in C.knockout_rounds(plan, final_gw) if r["gw"] == gw), None)
        if rnd is None:
            log.error("%s: no round is scheduled for GW%d.", self._label(cup), gw)
            return None
        all_fx = self.store.fixtures(cup["id"])
        fixtures = sorted((f for f in all_fx if f["round"] == rnd["round"]), key=lambda f: f["slot"])
        if not fixtures:
            log.error("%s: no fixtures saved for %s (GW%d).", self._label(cup), rnd["name"], gw)
            return None

        entries = {e["team_id"]: e for e in self.store.entries(cup["id"])}
        teams = sorted({t for f in fixtures for t in (f["home_team_id"], f["away_team_id"])})
        scores, removed, league_pos = self._context(cup, gw, teams)
        results = []
        try:
            for f in fixtures:
                results.append((f, f if f["status"] == "confirmed"
                                else C.decide_fixture(f, scores, removed, league_pos)))
        except C.MissingScores as e:
            self._hold(cup, e)
            return None

        self._check_corrections(cup, entries, gw, all_fx)
        done, changed = [], []
        place = C.knockout_finish_pos(plan, rnd)
        for f, r in results:
            row = {**f, "home_pts": r["home_pts"], "away_pts": r["away_pts"],
                   "winner_team_id": r["winner_team_id"], "decided_by": r["decided_by"],
                   "status": "confirmed"}
            done.append(row)
            loser = f["away_team_id"] if r["winner_team_id"] == f["home_team_id"] else f["home_team_id"]
            lost_pts = row["away_pts"] if loser == f["away_team_id"] else row["home_pts"]
            changed.append({**entries[loser], "status": "out", "out_gw": gw,
                            "out_reason": "removed" if loser in removed else "lost",
                            "result_pts": lost_pts, "finish_pos": place})
        self.store.put_fixtures(done)

        patch: dict = {}
        if gw >= final_gw:
            f, r = done[0], results[0][1]
            w = r["winner_team_id"]
            changed.append({**entries[w], "status": "winner", "out_gw": None, "out_reason": None,
                            "result_pts": f["home_pts"] if w == f["home_team_id"] else f["away_pts"],
                            "finish_pos": 1})
            patch.update({"status": "finished", "winner_team_id": w})
        else:
            seeds = [e["team_id"] for e in sorted(entries.values(), key=lambda e: e["seed"])]
            nxt = C.next_fixtures(plan, seeds, done, final_gw)
            self.store.put_fixtures([{**fx, "cup_id": cup["id"], "home_pts": None, "away_pts": None,
                                      "winner_team_id": None, "decided_by": None, "status": "scheduled"}
                                     for fx in nxt])
        self.store.put_entries(changed)
        log.info("%s: %s (GW%d) confirmed — %d ties.", self._label(cup), rnd["name"], gw, len(done))
        return patch

    def _check_corrections(self, cup: dict, entries: dict, gw: int, fixtures=None) -> None:
        """Compare the last two confirmed gameweeks' saved scores with the current
        ones. Differences are logged for the owner, never applied."""
        for g in (gw - 1, gw - 2):
            if g < (cup.get("start_gw") or 0):
                continue
            saved: dict[int, int] = {}
            if cup["format"] == "elimination":
                saved = {t: e["result_pts"] for t, e in entries.items()
                         if e.get("out_gw") == g and e.get("result_pts") is not None}
            else:
                for f in fixtures or []:
                    if f["gw"] == g and f["status"] == "confirmed":
                        for t, p in ((f["home_team_id"], f["home_pts"]), (f["away_team_id"], f["away_pts"])):
                            if p is not None:
                                saved[t] = p
            if not saved:
                continue
            now = self._pool(cup)
            current = self.src.scores(g, {t: now[t]["scored_in"] for t in saved if t in now})
            for t, p in saved.items():
                if t in current and current[t].anti_gw_pts != p:
                    msg = (f"{self._label(cup)}: GW{g} team {t} was confirmed on {p} pts, "
                           f"now {current[t].anti_gw_pts}. Result left as it was.")
                    log.warning("CORRECTION %s", msg)
                    self.corrections.append(msg)


# ── Dry-run report ────────────────────────────────────────────────────────────

def report(store: MemoryStore, season: str, names: dict[int, str]) -> None:
    nm = lambda t: f"{names.get(t, t)} [{t}]"
    for cup in sorted(store.cups(season), key=lambda c: c["id"]):
        label = CupEngine._label(cup)
        print(f"\n=== {label}: {cup['status']}, {cup['entrants']} entrants, "
              f"starts GW{cup['start_gw']}, last confirmed GW{cup['last_confirmed_gw']}")
        entries = store.entries(cup["id"])
        if cup["format"] == "elimination":
            for w in (cup["schedule"] or {}).get("weeks", []):
                out = sorted((e for e in entries if e.get("out_gw") == w["gw"]),
                             key=lambda e: e["finish_pos"])
                if out:
                    print(f"  GW{w['gw']}: {w['left']} left, out: " +
                          ", ".join(f"{nm(e['team_id'])} {e['result_pts']}" for e in out))
        else:
            for f in sorted(store.fixtures(cup["id"]), key=lambda f: (f["round"], f["slot"])):
                if f["status"] == "confirmed":
                    print(f"  GW{f['gw']} {f['round_name']}: ({f['home_seed']}) {nm(f['home_team_id'])} "
                          f"{f['home_pts']} v {f['away_pts']} {nm(f['away_team_id'])} ({f['away_seed']})"
                          f"  -> {names.get(f['winner_team_id'], f['winner_team_id'])} [{f['decided_by']}]")
        if cup.get("winner_team_id"):
            print(f"  WINNER: {nm(cup['winner_team_id'])}")


def run(dry_run: bool = False, first_gw: Optional[int] = None, final_gw: Optional[int] = None,
        competitions: Optional[list[str]] = None) -> int:
    from db import DEFAULT_SEASON
    season = DEFAULT_SEASON
    simulated = first_gw is not None or final_gw is not None
    if simulated and not dry_run:
        log.error("--first-gw / --final-gw are for replaying past gameweeks and need --dry-run.")
        return 1
    log.info("Cups — %s%s", datetime.now().strftime("%Y-%m-%d %H:%M"), "  [DRY RUN]" if dry_run else "")

    source = DbSource(season)
    if dry_run:
        store = MemoryStore()
    else:
        store = DbStore()
        try:
            store.cups(season)
        except TablesMissing:
            log.warning("Cup tables don't exist yet (run docs/sql/cups.sql). Nothing to do.")
            return 0

    engine = CupEngine(store, source, season,
                       first_gw=first_gw or C.FIRST_GW, final_gw=final_gw or C.FINAL_GW,
                       competitions=competitions or C.COMPETITIONS)
    if simulated:
        # Step through the gameweeks one at a time, as the real season will.
        for gw in range(engine.first_gw - 1, engine.final_gw + 1):
            source.as_of = gw
            rc = engine.run()
    else:
        rc = engine.run()
    if dry_run:
        report(store, season, source.team_names())
    for m in engine.held:
        log.warning("HELD %s", m)
    return rc
