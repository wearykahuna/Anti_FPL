"""
preview_data.py — the numbers behind the gameweek preview, and the checks they
must pass. Everything except fetch() is pure, so it can be tested offline.
"""

import sys
from collections import Counter
from datetime import datetime, timezone

from site_data import ROOT, CheckFailed, Site

sys.path.insert(0, str(ROOT / "Backend"))
from scoring import CHIP_PEN, FIRST_HALF_END, LAST_GW, SECOND_HALF_START  # noqa: E402

CHIPS = {"wildcard": "Wildcard", "freehit": "Free Hit",
         "bboost": "Bench Boost", "3xc": "Triple Captain"}
MAX_ON_PITCH = 5
MOVE_THRESHOLD = 4
LOOKBACK_GWS = 8   # as index.html: far enough back to get past Free Hits


def fetch(site: Site, gw: int) -> dict:
    """Raw rows for one gameweek. Manager names are deliberately never requested."""
    half_start = 1 if gw <= FIRST_HALF_END else SECOND_HALF_START
    picks = "team_id,squad,captain_id,vice_captain_id,active_chip"
    current = site.rows("gameweeks", "gw", "gw", is_current="eq.true")
    return {
        "current_gw": current[0]["gw"] if current else None,
        "teams": site.rows("teams", "team_id,team_name", "team_id", eligible="eq.true"),
        "players": site.rows("players", "player_id,web_name,team_short", "player_id"),
        "picks": site.rows("team_gw_selections", picks, "team_id", gw=f"eq.{gw}"),
        "recent_picks": site.rows("team_gw_selections", "gw," + picks, "team_id,gw",
                                  **{"and": f"(gw.gte.{gw - LOOKBACK_GWS},gw.lt.{gw})"}),
        # Earlier gameweeks only: gw_scores.active_chip is empty until games start.
        "past_chips": site.rows("gw_scores", "team_id,gw,active_chip", "team_id,gw",
                                active_chip="neq.",
                                **{"and": f"(gw.gte.{half_start},gw.lt.{gw})"}),
    }


def count_picks(picks: list[dict]) -> dict[str, Counter]:
    """Captain, vice and starting XI counts, the way players.html does them."""
    out = {"captain": Counter(), "vice": Counter(), "xi": Counter()}
    for p in picks:
        out["xi"].update((p["squad"] or [])[:11])
        if p["captain_id"]:
            out["captain"][p["captain_id"]] += 1
        if p["vice_captain_id"]:
            out["vice"][p["vice_captain_id"]] += 1
    return out


def podium(counts: Counter, players: dict, teams: int, most: int = MAX_ON_PITCH) -> dict:
    """
    Top three, plus anyone level with third, up to `most` shown. If more
    qualify, keep three and report how many more are tied on that number.
    """
    ordered = sorted(counts.items(), key=lambda kv: (-kv[1], players[kv[0]]["web_name"].casefold()))
    if not ordered:
        return {"players": [], "more_tied": 0, "tied_on": None}
    cutoff = ordered[min(3, len(ordered)) - 1][1]
    qualify = [kv for kv in ordered if kv[1] >= cutoff]
    shown = qualify if len(qualify) <= most else qualify[:3]
    values = list(counts.values())
    rows = []
    for pid, n in shown:
        rank = 1 + sum(v > n for v in values)
        rows.append({
            "player_id": pid,
            "name": players[pid]["web_name"],
            "club": players[pid]["team_short"],
            "count": n,
            "pct": round(100 * n / teams, 1),
            "rank": f"={rank}" if values.count(n) > 1 else str(rank),
        })
    more = len(qualify) - len(shown)
    return {"players": rows, "more_tied": more, "tied_on": cutoff if more else None}


def chip_table(picks: list[dict], past: list[dict], gw: int, teams: int) -> dict:
    """Played this week, used and left, inside the current half only."""
    first = gw <= FIRST_HALF_END
    half = (1, FIRST_HALF_END) if first else (SECOND_HALF_START, LAST_GW)
    now = {(p["team_id"], (p["active_chip"] or "").lower()) for p in picks}
    # Sets of (team, chip): a chip is only ever used once per half.
    used = now | {(r["team_id"], r["active_chip"].lower())
                  for r in past if half[0] <= r["gw"] < gw}
    rows = []
    for key, label in CHIPS.items():
        n_used = sum(c == key for _, c in used)
        rows.append({"chip": key, "label": label,
                     "played": sum(c == key for _, c in now),
                     "used": n_used, "left": teams - n_used,
                     "penalty": CHIP_PEN.get(key)})
    return {"played_total": sum(r["played"] for r in rows), "half": 1 if first else 2,
            "deadline_gw": half[1], "rows": rows}


def transfers(picks: list[dict], recent: list[dict], players: dict, teams: int) -> dict | None:
    """
    Most bought and sold, from the change in each team's squad. A Free Hit squad
    goes back the week after, so compare with the last squad that wasn't one,
    and leave out teams on a Free Hit now (those players are only borrowed).
    """
    base: dict[int, dict] = {}
    for r in recent:
        if (r["active_chip"] or "").lower() != "freehit" and \
                r["gw"] > base.get(r["team_id"], {"gw": 0})["gw"]:
            base[r["team_id"]] = r
    bought, sold = Counter(), Counter()
    for p in picks:
        if p["team_id"] not in base or (p["active_chip"] or "").lower() == "freehit":
            continue
        new, old = set(p["squad"]), set(base[p["team_id"]]["squad"])
        bought.update(new - old)
        sold.update(pid for pid in old - new if pid in players)
    if min(max(bought.values(), default=0), max(sold.values(), default=0)) < 2:
        return None   # nothing worth a page
    return {"in": podium(bought, players, teams, most=3), "out": podium(sold, players, teams, most=3)}


def movers(now: Counter, before: Counter, players: dict) -> dict:
    """Biggest rise and fall in captains since last week, if big enough."""
    change = {p: now[p] - before[p] for p in set(now) | set(before) if p in players}

    def pick(sign: int):
        best = max((sign * d for d in change.values()), default=0)
        if best < MOVE_THRESHOLD:
            return []
        return [{"player_id": p, "name": players[p]["web_name"],
                 "club": players[p]["team_short"], "before": before[p], "now": now[p]}
                for p in sorted(change, key=lambda p: players[p]["web_name"])
                if sign * change[p] == best]

    return {"rise": pick(1), "fall": pick(-1)}


def build(raw: dict, gw: int) -> dict:
    """Run every check, then return what the pages and captions use."""
    if raw["current_gw"] != gw:
        # Behind = the deadline may only just have passed. Ahead = a wrong --gw.
        behind = raw["current_gw"] is None or raw["current_gw"] < gw
        raise CheckFailed(f"The site is on GW{raw['current_gw']}, not GW{gw}.", retry=behind)

    names = {t["team_id"]: t["team_name"] for t in raw["teams"]}
    if not names:
        raise CheckFailed("No eligible teams came back.")
    picks = [p for p in raw["picks"] if p["team_id"] in names]
    recent = [p for p in raw["recent_picks"] if p["team_id"] in names]
    prev = [p for p in recent if p["gw"] == gw - 1]
    n = len(names)

    repeated = [t for t, c in Counter(p["team_id"] for p in picks).items() if c > 1]
    if repeated:
        raise CheckFailed(f"{names[repeated[0]]} has more than one set of picks for GW{gw}.")
    missing = names.keys() - {p["team_id"] for p in picks}
    if missing:
        raise CheckFailed(f"{len(missing)} of {n} teams have no GW{gw} picks yet.", retry=True)
    for p in picks:
        if len(set(p["squad"] or [])) != 15:
            raise CheckFailed(f"{names[p['team_id']]} doesn't have a 15-player squad.")
        if p["captain_id"] not in p["squad"]:
            raise CheckFailed(f"{names[p['team_id']]}'s captain isn't in their squad.")
        chip = (p["active_chip"] or "").lower()
        if chip and chip not in CHIPS:
            raise CheckFailed(f"{names[p['team_id']]} played an unknown chip: {chip}.")

    players = {p["player_id"]: p for p in raw["players"]}
    unknown = {pid for p in picks for pid in p["squad"]} - players.keys()
    if unknown:
        raise CheckFailed(f"{len(unknown)} picked players aren't in the players table.")

    counts, before = count_picks(picks), count_picks(prev)
    total = sum(counts["captain"].values())
    if total != n:
        raise CheckFailed(f"Captain counts add up to {total}, not {n} teams.")
    if prev and counts == before:
        raise CheckFailed(f"GW{gw} counts are identical to GW{gw - 1}: last week's data?")

    return {
        "gw": gw,
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "teams": n,
        "captains": podium(counts["captain"], players, n),
        "most_started": podium(counts["xi"], players, n),
        "transfers": transfers(picks, recent, players, n),
        "chips": chip_table(picks, raw["past_chips"], gw, n),
        "movers": movers(counts["captain"], before["captain"], players) if prev
                  else {"rise": [], "fall": []},
    }
