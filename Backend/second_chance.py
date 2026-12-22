"""
second_chance.py — constants for the 2nd Chance antifpl competition.
=====================================================================
One place for every number/ID that defines the 2nd Chance rules, so the
enrolment task, scoring and (later) the frontend config agree.

Rules in one paragraph
----------------------
2nd Chance is a fresh, 0-points-start competition running GW20 -> GW38 of the
same season. Everyone already scored in the main game (league MAIN_LEAGUE_ID,
minus teams purged via excluded_teams.txt) is enrolled automatically up to the
GW20 deadline. Anyone else can join via JOIN_LEAGUE_ID with a team created for
GW20 or later (the joining team's `started_event`). A team created for GW21..
GW24 is a "late joiner" and is charged LATE_PEN_PER_GW for every 2nd Chance
gameweek it missed. Joining is closed after LATE_JOIN_LAST_GW.
"""

MAIN_LEAGUE_ID      = 400754    # existing overall Anti FPL league -> auto-enrol pool
JOIN_LEAGUE_ID      = 2537440   # new 2nd Chance league (auto-join code ifox1z)
JOIN_LEAGUE_CODE    = "ifox1z"
JOIN_URL            = "https://fantasy.premierleague.com/leagues/auto-join/ifox1z"

START_GW            = 20        # 2nd Chance scoring starts here; everyone on 0
LATE_JOIN_LAST_GW   = 24        # a team whose first GW is later than this is not scored
LATE_PEN_PER_GW     = 99        # pts per missed 2nd Chance GW (late joiners)


def late_gws(started_event: int) -> int:
    """How many 2nd Chance gameweeks a team missed by being created late."""
    return max(0, int(started_event) - START_GW)


def late_penalty(started_event: int) -> int:
    return late_gws(started_event) * LATE_PEN_PER_GW


def can_join(started_event: int | None) -> bool:
    """A team may be scored iff its first GW is no later than LATE_JOIN_LAST_GW."""
    return started_event is not None and int(started_event) <= LATE_JOIN_LAST_GW
