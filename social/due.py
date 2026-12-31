"""
due.py — which gameweek needs a preview right now? Prints its number, or nothing.

The cloud job asks this every 10 minutes. Deadlines come from the database each
time, so a moved deadline or midweek round needs no changes here.
"""

import sys
from datetime import datetime, timedelta, timezone

from site_data import Site

# Picks land about 40 minutes after the deadline; first kick-off is 90 after it.
OPENS = timedelta(minutes=30)
CLOSES = timedelta(minutes=90)


def due(gameweeks: list[dict], now: datetime) -> int | None:
    for g in gameweeks:
        if g["deadline"]:
            since = now - datetime.fromisoformat(g["deadline"].replace("Z", "+00:00"))
            if OPENS <= since < CLOSES:
                return g["gw"]
    return None


if __name__ == "__main__":
    gw = due(Site().rows("gameweeks", "gw,deadline", "gw"), datetime.now(timezone.utc))
    print(gw or "")
    sys.exit(0)
