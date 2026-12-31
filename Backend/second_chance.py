"""
second_chance.py — constants for the 2nd Chance antifpl competition.
=====================================================================
One place for every number/ID that defines the 2nd Chance rules, so the
enrolment task, scoring and (later) the frontend config agree.

Rules in one paragraph
----------------------
2nd Chance is a fresh, 0-points-start competition running GW20 -> GW38 of the
same season. Everyone in league MAIN_LEAGUE_ID (minus teams purged via
excluded_teams.txt) is enrolled automatically up to the GW20 deadline, including
teams created too late to be in the main game. Anyone else can join via JOIN_LEAGUE_ID with a team created for
GW20 or later (the joining team's `started_event`). A team created for GW21..
GW21+ is a "late joiner" and is charged LATE_PEN_PER_GW for every 2nd Chance
gameweek it missed. Joining is open-ended (any team created for a gameweek up
to the end of the season), the charge is always LATE_PEN_PER_GW per missed GW.

GW20 transfer hits don't count in 2nd Chance: a brand-new team has unlimited
free transfers before its first deadline, so everyone gets the same. Every other
GW20 penalty applies, and the main game still charges the hits. Main teams share
one gw_scores row between both games, so the hit is taken off when the row is
READ for 2nd Chance (points_in_2c here; waiveHits in second_chance.html,
team_history.html and badges.html). 2c teams are stored with no GW20 hit.
"""

MAIN_LEAGUE_ID      = 400754    # existing overall Anti FPL league -> auto-enrol pool
JOIN_LEAGUE_ID      = 2537440   # new 2nd Chance league (auto-join code ifox1z)
JOIN_LEAGUE_CODE    = "ifox1z"
JOIN_URL            = "https://fantasy.premierleague.com/leagues/auto-join/ifox1z"

START_GW            = 20        # 2nd Chance scoring starts here; everyone on 0
LAST_GW             = 38        # final gameweek of the season; no join cutoff before it
LATE_PEN_PER_GW     = 99        # pts per missed 2nd Chance GW (late joiners)


def points_in_2c(row: dict) -> int:
    """A gw_scores row's anti points as they count in 2nd Chance (no GW20 hits)."""
    pts = row.get("anti_gw_pts") or 0
    return pts - (row.get("hit_pts") or 0) if row.get("gw") == START_GW else pts


def late_gws(started_event: int) -> int:
    """How many 2nd Chance gameweeks a team missed by being created late."""
    return max(0, int(started_event) - START_GW)


def late_penalty(started_event: int) -> int:
    return late_gws(started_event) * LATE_PEN_PER_GW


def can_join(started_event: int | None) -> bool:
    """Joining is open-ended: any team with a known first GW within the season."""
    return started_event is not None and int(started_event) <= LAST_GW
