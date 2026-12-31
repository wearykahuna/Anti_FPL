# Anti FPL

A live dashboard for **Anti FPL** — Fantasy Premier League where the **lowest score wins**. Managers play a normal FPL team; the twist is in the scoring (penalties for inactive players, big bank, transfer hits, etc.). Rules: [rules.html](rules.html) / the docstring in [Backend/scoring.py](Backend/scoring.py).

This README is the **single "get back up to speed" page**: what runs where, which accounts/services are involved, where secrets live, and how to operate it. Deeper detail: [Brief.md](Brief.md) (see the *staleness* note in [§12](#12-known-stale-docs--gaps)).

> **Conventions:** no secrets are written in this file — only *where* they live. Items marked **⚠ CONFIRM** are things inferred from the repo that could not be verified from code (they live in a dashboard); check them next time you're in that dashboard and delete the marker.

---

## 1. At a glance

| Thing | Value |
|---|---|
| Live site (today) | GitHub Pages — `https://wearykahuna.github.io/Anti_FPL/` **⚠ CONFIRM** |
| Target site | `https://antifpl.com` (domain on Cloudflare) — migration in [§9](#9-migration-to-antifplcom-on-cloudflare) |
| Repo | `github.com/wearykahuna/Anti_FPL` (aim: make private after migration) |
| Database | Supabase (Postgres + REST/PostgREST), project ref `qudcjhmbextpfdgdxihs` |
| Data source | FPL official API only (`fantasy.premierleague.com/api`) |
| Backend | Python 3.12, run by GitHub Actions |
| Scheduler for the live loop | **cron-job.org** job [8427273](https://console.cron-job.org/jobs/8427273) → triggers `live.yml` **⚠ CONFIRM** (see [§5](#5-scheduling--why-cron-joborg)) |
| Analytics | GoatCounter — `antifpl.goatcounter.com` |
| Frontend | Static HTML/JS, no build step; pages call Supabase directly from the browser |
| Season tracked | 2026/27 (38 GWs; halves split at GW19). Season key auto-detected in `Backend/db.py` (`DEFAULT_SEASON`) |

---

## 2. Architecture

```mermaid
flowchart LR
  subgraph External
    FPL[("FPL official API<br/>fantasy.premierleague.com")]
    CJO["cron-job.org<br/>job 8427273<br/>(every ~5 min)"]
  end

  subgraph GitHub["GitHub: wearykahuna/Anti_FPL"]
    direction TB
    GHA["GitHub Actions<br/>live.yml · second_chance.yml<br/>reference.yml · snapshot.yml<br/>manual.yml · tests.yml"]
    REPO[("Repo<br/>HTML + Backend + snapshots/")]
  end

  subgraph Backend["Python backend (runs inside Actions)"]
    W["worker.py → tasks/scheduler.py<br/>refresh_live → recalc_scores<br/>→ finalize_gw"]
    T["run_task.py &lt;task&gt;<br/>reference · picks · 2nd chance · snapshot"]
  end

  SB[("Supabase<br/>Postgres + PostgREST")]

  subgraph Hosting["Static hosting"]
    CF["Cloudflare Pages<br/>antifpl.com (target)"]
    GHP["GitHub Pages<br/>(current)"]
  end

  USER(["Browser<br/>players / managers"])
  GC["GoatCounter<br/>antifpl.goatcounter.com"]

  CJO -- "workflow_dispatch<br/>(GitHub API + PAT)" --> GHA
  GHA --> W
  GHA --> T
  W -- "fixtures, live pts, picks" --> FPL
  T --> FPL
  W -- "upsert (service key)" --> SB
  T -- "upsert (service key)" --> SB
  GHA -- "snapshot commits (Mon)" --> REPO
  REPO -- "deploy on push" --> CF
  REPO -. "current" .-> GHP
  USER --> CF
  USER -. "today" .-> GHP
  USER -- "read (anon key, direct REST)" --> SB
  USER -- "page-view beacon" --> GC
```

**Data flow in one sentence:** cron-job.org pokes GitHub Actions → Actions runs the Python worker → worker reads FPL, computes Anti-FPL scores, upserts to Supabase → browsers read Supabase directly (2-minute refresh on live boards). No server, no build, no generated JSON.

### Live tick state machine (`Backend/tasks/scheduler.py`)

```mermaid
stateDiagram-v2
  [*] --> Idle
  Idle --> Live: fixture in play or kicks off ≤15 min
  Live --> Settling: block of fixtures ends (bonus pts landing)
  Settling --> Provisional: all fixtures finished_provisional
  Provisional --> Finalize: all fixtures officially finished
  Finalize --> Idle: finalize_gw clears flags (once per GW)
  Idle --> [*]: worker exits in ~15s if nothing within horizon
```

`worker.py` loops ticks inside one Actions run: 60 s while live/settling/provisional/finalize, 300 s while waiting; `--exit-when-idle --idle-horizon 15` ends the run early when nothing is imminent so idle runs are cheap.

---

## 3. Accounts & services

| Service | What for | Where to look | Notes |
|---|---|---|---|
| **GitHub** (`wearykahuna`) | Repo, Actions, (current) Pages | Settings → Secrets and variables → Actions; Settings → Pages | Free-plan private repos get 2,000 Actions min/month — see [§9](#9-migration-to-antifplcom-on-cloudflare) |
| **Supabase** | Postgres store the whole site reads | Dashboard → project `qudcjhmbextpfdgdxihs` → Settings → API / SQL editor | URL is public (hard-coded in every page). Two keys, see [§4](#4-secrets--keys) |
| **cron-job.org** | Reliable triggers: live loop (8427273) + 2nd Chance (9145904) | [8427273](https://console.cron-job.org/jobs/8427273) · [9145904](https://console.cron-job.org/jobs/9145904) | Needs a GitHub PAT — see [§5](#5-scheduling--why-cron-joborg). **⚠ CONFIRM** URL/headers/schedule |
| **Cloudflare** | Domain `antifpl.com` (registrar/DNS) + target Pages host | dash.cloudflare.com | Pages project not yet created |
| **GoatCounter** | Privacy-friendly page-view analytics | `https://antifpl.goatcounter.com` | Snippet in every page `<head>`; check allowed-domains setting when moving to antifpl.com |
| **FPL API** | Only external data source | — | Unauthenticated; no key. Wrapped in `Backend/fpl_api.py` |
| **PythonAnywhere** | Legacy only — old Anti FPL site was scraped from here | `Backend/archive/fetch_data.py` | Not used by the current pipeline (scoring is computed locally) |

---

## 4. Secrets & keys

Names and locations only — never commit values.

| Name | Used by | Lives in | Privilege |
|---|---|---|---|
| `SUPABASE_URL` | Backend + all HTML | GitHub Actions secret, local `.env`, hard-coded in HTML | Public |
| `SUPABASE_KEY` (service_role) | Backend writes | GitHub Actions secret `SUPABASE_KEY`, local `.env` (gitignored) | **Secret** — bypasses RLS |
| Supabase **anon** key | Browser REST reads | Hard-coded in each HTML page | Public by design (read-only via RLS) |
| GitHub **PAT** (needs Actions: read & write on this repo) | cron-job.org → `workflow_dispatch` | Stored inside the cron-job.org job's request headers **⚠ CONFIRM** | **Secret** — rotate if leaked/expired; fine-grained PATs expire! |

Local setup: copy values into `.env` (see header comments in the file for where to find each in Supabase). Start with the anon key for read-only audits; switch to service_role only for `--apply` steps. `.env` is gitignored.

**Expiry watch-list:** the GitHub PAT used by cron-job.org (a silent expiry = live scoring stops while the site looks fine). Calendar a reminder for its expiry date.

---

## 5. Scheduling & why cron-job.org

GitHub's own `schedule:` cron **silently drops runs under load** (measured Sept 2026: 6 of 20 requested Saturday occurrences ran, some 30 min – 4.5 h late). So the live loop is deliberately **not** scheduled in GitHub:

- [`live.yml`](.github/workflows/live.yml) has `workflow_dispatch` only. An external scheduler (**cron-job.org job 8427273**) calls the GitHub API every ~5 minutes to dispatch it.
  - Expected request: `POST https://api.github.com/repos/wearykahuna/Anti_FPL/actions/workflows/live.yml/dispatches` with header `Authorization: Bearer <PAT>` and body `{"ref":"main"}`. **⚠ CONFIRM** against the job's settings, then replace this bullet with the real details.
  - Each run is capped at 4 minutes (`--max-minutes 4`) so it always finishes before the next trigger; `concurrency: anti-fpl-live` means overlapping triggers queue rather than collide.
- [`second_chance.yml`](.github/workflows/second_chance.yml) is also `workflow_dispatch` only, triggered by a **second cron-job.org job** so 2nd Chance newcomers (`scored_in='2c'`) update close to the live cadence. Main-game teams in the 2nd Chance table already update with the live loop (they share `gw_scores`).
  - Same request as the live job but with `.../workflows/second_chance.yml/dispatches`, same PAT, body `{"ref":"main"}`.
  - Schedule: every 5 min during match windows (e.g. Fri–Mon 11:00–22:00 UTC), every 30–60 min otherwise, to save Actions minutes. Job: [9145904](https://console.cron-job.org/jobs/9145904).
- Lower-stakes jobs still use GitHub's own cron (a dropped run just costs freshness): see the table below.

- [`gw_preview.yml`](.github/workflows/gw_preview.yml) is triggered by a **third cron-job.org job**, every 10 min from 10:00 to 21:59 UTC. Copy the 2nd Chance job and change the URL to `.../workflows/gw_preview.yml/dispatches`; same PAT, body `{"ref":"main"}`. It exits in seconds unless a deadline passed 30–90 min ago.

### Workflow inventory

| Workflow | Trigger | What it does | Cost note |
|---|---|---|---|
| [live.yml](.github/workflows/live.yml) | cron-job.org (dispatch) | `worker.py` adaptive live scoring loop | Exits in ~15 s when idle |
| [second_chance.yml](.github/workflows/second_chance.yml) | cron-job.org (dispatch), 5 min in match windows | Enrol + score 2nd Chance newcomers | Self-gating; independent of live loop; ~1 min setup per run |
| [reference.yml](.github/workflows/reference.yml) | GH cron 03:17 & 13:17 UTC | `refresh_reference` — fixtures, players, GW deadlines | Dropped run non-fatal (scheduler self-heals current GW) |
| [snapshot.yml](.github/workflows/snapshot.yml) | GH cron Mon 02:43 UTC | JSON archive to `snapshots/<season>/`, **commits to main** | Only workflow with write permission |
| [gw_preview.yml](.github/workflows/gw_preview.yml) | cron-job.org (dispatch), 10 min; or manual with a gameweek | Preview images, captions and reels as downloads. **Never posts** | Free while the repo is public; if it goes private, narrow the hours |
| [manual.yml](.github/workflows/manual.yml) | Manual dispatch | Task menu (backfills, recalc, create_mini_league, …) | `purge_teams` intentionally excluded — run locally |
| [tests.yml](.github/workflows/tests.yml) | Push / PR touching Backend, social or workflows | YAML parse check + `pytest Backend/tests` + `pytest social/tests` | |

---

## 6. Repo map

```
index.html                  Overall live leaderboard (home)
mini_league.html            Mini-league live leaderboard (one league via invite_code)
second_chance.html          2nd Chance (GW20→38) leaderboard
weekly_stats.html           Per-GW stats, overall
mini_league_weekly_stats.html  Per-GW stats, mini-league
players.html · team_history.html · badges.html · cups.html (placeholder) · rules.html
nav.js · shared.css         Shared header/nav and styles; nav.js also holds window.topTiers()
global_dashboard.html · mini_league_dashboard.html   Older rich-stats dashboards
Backend/
  fpl_api.py   FPL API wrapper           scoring.py  Pure scoring engine (no I/O)
  db.py        Supabase helpers          worker.py   Adaptive loop around scheduler
  run_task.py  `python run_task.py <task>` entrypoint
  second_chance.py  2nd Chance constants  snapshot.py  Weekly snapshot writer
  tasks/       One module per job (scheduler, refresh_*, recalc_*, finalize_gw, enrol/score_second_chance, …)
  sql/         One-off DDL: second_chance.sql, whitelist.sql (run in Supabase SQL editor)
  tests/       pytest
snapshots/<season>/         Weekly committed JSON (audit trail only — no page reads them)
.github/workflows/          See §5
```

### Shared frontend logic worth knowing
- **Top-slice tiers** (`window.topTiers` in `nav.js`): ≤30 teams → Top 3; 31–300 → Top 10%; >300 → Top 10 + Top 10%. One place to change it for every page and season.
- Live boards refresh from Supabase every 2 minutes.
- 2nd Chance totals are computed **client-side** as sum(`anti_gw_pts`, GW ≥ 20), less any GW20 transfer hits (`waiveHits`) — never read `anti_total` for 2C.

---

## 7. Supabase

Frontend and backend share one project. Pages query **PostgREST directly** (no API layer).

| Table | Purpose |
|---|---|
| `teams` | One row per team per season (`eligible` flag) |
| `gw_scores` | Per team per GW: FPL pts, penalty breakdown, `anti_total`, live/provisional flags, `late_pen_pts` |
| `team_gw_selections` | Squad (15 IDs), captain, vice per team per GW |
| `player_gw_scores` | Per player per GW: minutes, base pts, anti pts |
| `players` · `fixtures` · `gameweeks` | FPL reference data (`gameweeks.is_current` is self-healed by the scheduler) |
| `mini_leagues` · `mini_league_members` | Named subsets, looked up by `invite_code` (e.g. `KINGANTI2627`) |
| `second_chance_entries` | 2nd Chance entry list (`scored_in` = `main` or `2c`); DDL in `Backend/sql/second_chance.sql` |
| `whitelist` | Permanent record of valid 2026/27 teams (league 400754) — independent of `teams.eligible`; DDL in `Backend/sql/whitelist.sql` |

2nd Chance teams scored by the 2C pipeline use a separate **season key `<season>-2C`** so they can never leak into main-game pages.

Key league IDs: overall Anti FPL = **400754**; 2nd Chance join league = **2537440** (`started_event ≤ 24` auto-enrol; later joiners take 99 pts per missed GW). Constants in `Backend/second_chance.py`.

---

## 8. Operations runbook

| I want to… | Do this |
|---|---|
| Live scores stopped updating | 1) Actions tab → is `Live scoring` firing? 2) If no runs: cron-job.org job 8427273 — history/failures, **PAT expired?** 3) If runs failing: read the log; check Supabase/FPL API status |
| Force a recalculation | Actions → *Manual task* → `recalc_gw` (set `gw_from`/`gw_to`) or `recalc_scores` |
| Add a new team | *Manual task* → `score_new_team` (`team_id`) |
| Add a mini-league | *Manual task* → `create_mini_league` (`league_id` + `invite_code`) |
| Run a task locally | `cd Backend && python run_task.py <task>` (needs `.env`) |
| Audit / repair | `audit_teams`, `repair_bank` are dry-run by default; `purge_teams` **local only** |
| Run tests | `pip install -r requirements-dev.txt && python -m pytest Backend/tests -q` |
| Restore a previous state | `snapshots/<season>/` has weekly JSON of `teams` + `gw_scores` |
| New season | Check `DEFAULT_SEASON` detection in `Backend/db.py`, update `Backend/second_chance.py` constants, league IDs, and the mini-league `invite_code`s |

---

### Gameweek preview posts (`social/`)

`python social/preview.py --gw 19 --wait` (or `/gw-preview 19` in Claude Code) waits for picks, checks the numbers, then writes images, `captions.txt` and reels to `social/out/gw19/preview/`. It is read-only and never posts.

- **First time:** `pip install -r social/requirements.txt`, then `python -m playwright install chromium`.
- **Practice run:** add `--mock` (last week's picks, stamped MOCK-UP).
- **Fix a number:** edit `data.json` in the output folder and run again with `--redraw`.
- **In the cloud:** Actions → *Gameweek preview* → download from the run's Artifacts.
- **New clubs:** add their shirt colours to `KITS` in `social/pages.py`.

## 9. Migration to antifpl.com on Cloudflare

Goal: serve from `https://antifpl.com` via Cloudflare Pages, then make this repo private. **Status: not started.**

1. **Cloudflare Pages:** Workers & Pages → Create → Pages → Connect to Git (grant the Cloudflare GitHub App to this repo only). Production branch `main`, no build command, output dir `/` (or `site/` if the web files are separated out — see step 2). Verify on the `*.pages.dev` preview URL.
2. **Don't publish non-site files:** `Backend/`, `snapshots/` (~60 MB), `.github/`, `.env`-adjacent notes would be served as static files. Either move site files into a `site/` folder, or add a `_headers`/`_redirects` block for those paths.
3. **Attach domain:** Pages project → Custom domains → `antifpl.com` + `www.antifpl.com`. Redirect www → apex. SSL/TLS Full (strict), Always Use HTTPS.
4. **Cut over:** disable GitHub Pages; update any shared links; confirm GoatCounter accepts the new domain.
5. **Go private (after 1–4 verified):**
   - **Actions minutes:** private Free-plan repos get 2,000 min/month. `second_chance.yml` (every 5 min in match windows) + live loop + reference/snapshot can exceed this. Check Settings → Billing → Actions usage first; consider GitHub Pro or moving the loop to a Cloudflare Worker cron.
   - **Secrets history:** confirm the service key was never committed — going private does not undo past exposure.
   - Confirm Cloudflare still deploys after a trivial push; confirm the cron-job.org PAT still dispatches `live.yml`.
6. **Rollback** (before step 5): re-enable GitHub Pages; DNS additions are non-destructive.

---

## 10. Scoring (summary — canonical: `Backend/scoring.py`, `rules.html`)

Lowest total wins. +9 per 0-minute player in the final XI (all 15 on Bench Boost); +25 if bank > £3.0m; +4 per transfer hit (adds); +15 if both captain and vice play 0 minutes; per required unused chip at GW19 and GW38: Bench Boost +40, Triple Captain +25 (Wildcard and Free Hit exempt). Live-GW nuances: chip penalties never apply mid-GW; inactive/C-VC only count once a fixture has finished; bank and hits apply immediately.

---

## 11. Roadmap / ideas
- **Cups** — `cups.html` is a placeholder; engine in `Backend/anti_fpl_cup.py` (10 rounds from GW29, up to 1024 entrants) isn't wired to a UI. Work happens on branch `cups-construction`.
- Fix the live "pending" penalty under-count (players likely-but-not-yet-confirmed inactive).
- Weekly commentary tab.
- Failure alerting for the live loop (e.g. a heartbeat check on `gameweeks`/`gw_scores` freshness).

---

## 12. Known stale docs & gaps

- [Brief.md](Brief.md) §3, §9 still mention `anti_fpl.yml` and `deploy_pages.yml`, which no longer exist (workflows were split: `live`, `reference`, `snapshot`, `second_chance`, `manual`, `tests`), and say the Supabase key is "anon"-only for the backend (writes use the **service_role** key). Treat this README as the source of truth for infrastructure; Brief.md is still good for product/scoring background.
- Items marked **⚠ CONFIRM** above (cron-job.org job config, current Pages URL) were inferred from the repo, not read from the dashboards.
