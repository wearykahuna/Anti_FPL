"""
preview.py — gameweek preview generator. Read-only; never posts anything.

    python social/preview.py --gw 19 [--wait] [--mock] [--only images captions reels]
                                       [--page captains] [--redraw]

Output goes in one folder per gameweek: social/out/gw19/preview/. A mock run
uses last week's picks, stamps every page, and saves to preview-mock/ instead.
To correct a number, edit data.json and run again with --redraw.
Images and captions come first, so you can start posting while the reels film.
"""

import argparse
import json
import sys
import time

import requests

import captions
import film
import pages
from preview_data import build, fetch
from site_data import ROOT, CheckFailed, Site

RETRY_SECONDS = 120
MAX_WAIT_SECONDS = 60 * 60


def load(gw: int, wait: bool, mock_as: int | None = None) -> dict:
    site = Site()
    start = time.monotonic()
    give_up = start + MAX_WAIT_SECONDS
    while True:
        try:
            # Wait 10 minutes for every bank, then go without: the post matters more.
            need_banks = wait and time.monotonic() - start < 600
            return build(fetch(site, gw), gw, mock_as, need_banks)
        except (CheckFailed, requests.RequestException) as e:
            retry = getattr(e, "retry", True)   # network errors are worth retrying
            if not (wait and retry) or time.monotonic() + RETRY_SECONDS > give_up:
                raise
            print(f"{e} Trying again in 2 minutes.", flush=True)
            time.sleep(RETRY_SECONDS)


def show(d: dict) -> None:
    print(f"GW{d['gw']}: {d['teams']} teams, all checks passed")
    if d["banks_unknown"]:
        print(f"WARNING: {d['banks_unknown']} teams' banks are unknown, so a +25 could be missing")
    for r in d["bank_fines"]:
        print(f"BANK PENALTY: {r['team']}, {r['bank'] / 10:.1f}m, +{r['penalty']}")
    if d["chip_fines"]:
        c = d["chip_fines"]
        print(f"\nChip penalties: {c['teams']} teams, {c['points']} points")
        for r in c["rows"]:
            print(f"  +{r['penalty']}  {r['teams']:>2} teams  highest: {r['top_team']} ({r['top_place']})")
    for title, key in (("Captains", "captains"), ("Most started", "most_started")):
        print(f"\n{title}")
        for p in d[key]["players"]:
            print(f"  {p['rank']:>3}  {p['name']} ({p['club']})  {p['count']}  {p['pct']}%")
        if d[key]["more_tied"]:
            print(f"       +{d[key]['more_tied']} more tied on {d[key]['tied_on']}")
    if d.get("transfers"):
        for way in ("in", "out"):
            g = d["transfers"][way]
            more = f"  (+{g['more_tied']} more tied on {g['tied_on']})" if g["more_tied"] else ""
            print(f"\nTransferred {way}: " + ", ".join(f"{p['name']} {p['count']}" for p in g["players"]) + more)
    print(f"\nChips: {d['chips']['played_total']} played")
    for c in d["chips"]["rows"]:
        pen = f"  +{c['penalty']} if unused" if c["penalty"] else ""
        print(f"  {c['label']:<15} played {c['played']:>2}  used {c['used']:>2}  left {c['left']:>2}{pen}")
    print("\nOn the move")
    for way in ("rise", "fall"):
        for p in d["movers"][way]:
            print(f"  {way}: {p['name']} {p['before']} -> {p['now']}")


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description="Gameweek preview generator")
    ap.add_argument("--gw", type=int, required=True)
    ap.add_argument("--wait", action="store_true", help="retry for up to an hour until picks land")
    ap.add_argument("--mock", action="store_true", help="use last week's picks, stamped MOCK-UP")
    ap.add_argument("--page", choices=list(pages.PAGES), help="draw just one page")
    ap.add_argument("--only", nargs="+", choices=["images", "captions", "reels"],
                    help="make just these")
    ap.add_argument("--redraw", action="store_true", help="reuse the saved data.json as it is")
    args = ap.parse_args()

    out = ROOT / "social" / "out" / f"gw{args.gw}" / ("preview-mock" if args.mock else "preview")
    saved = out / "data.json"
    try:
        data = (json.loads(saved.read_text(encoding="utf-8")) if args.redraw
                else load(args.gw - 1, args.wait, args.gw) if args.mock else load(args.gw, args.wait))
    except (CheckFailed, requests.RequestException) as e:
        print(f"STOPPED: {e}", file=sys.stderr)
        return 1

    if not args.redraw:
        out.mkdir(parents=True, exist_ok=True)
        saved.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    show(data)
    wanted = args.only or (["images", "captions"] if args.page else ["images", "captions", "reels"])
    if "captions" in wanted:
        (out / "captions.txt").write_text(captions.as_text(data), encoding="utf-8")
    if "images" in wanted:
        pages.render(data, out, args.page)
    if "reels" in wanted:
        print(f"\nReady to post from {out}. Filming the reels...", flush=True)
        film.make(data, out / "reels")
    print(f"\nSaved to {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
