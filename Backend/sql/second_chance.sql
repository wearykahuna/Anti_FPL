-- 2nd Chance antifpl — entry list.
-- Run once in the Supabase SQL editor. Safe to re-run.
--
-- One row per team in the 2nd Chance competition. Written ONLY by
-- Backend/tasks/enrol_second_chance.py; the frontend reads it.
-- It deliberately holds no scores: for 'main' teams the existing gw_scores rows
-- (gw >= 20) are the 2nd Chance scores, so the live loop does no extra work.

create table if not exists second_chance_entries (
  id             bigint generated always as identity primary key,
  season         text        not null,
  team_id        bigint      not null,
  source         text        not null check (source in ('auto','join')),
  scored_in      text        not null check (scored_in in ('main','2c')),
  started_event  int         not null,           -- first GW of the FPL team
  late_gws       int         not null default 0, -- 2nd Chance GWs missed (started_event - 20)
  late_pen_pts   int         not null default 0, -- late_gws * 99
  enrolled_at    timestamptz not null default now(),
  unique (season, team_id)
);

create index if not exists second_chance_entries_season_idx
  on second_chance_entries (season);

-- Public read (the site uses the anon key), same as the other tables.
alter table second_chance_entries enable row level security;

drop policy if exists "public read second_chance_entries" on second_chance_entries;
create policy "public read second_chance_entries"
  on second_chance_entries for select using (true);

-- WRITES: the backend uses SUPABASE_KEY. If that is the service_role key, no
-- policy is needed. If it is the anon key (as Brief.md describes), uncomment
-- the two policies below — but note that lets anyone with the public key
-- write to this table, exactly as the other tables currently allow.
-- drop policy if exists "anon insert second_chance_entries" on second_chance_entries;
-- create policy "anon insert second_chance_entries"
--   on second_chance_entries for insert with check (true);
-- drop policy if exists "anon update second_chance_entries" on second_chance_entries;
-- create policy "anon update second_chance_entries"
--   on second_chance_entries for update using (true) with check (true);

-- ── gw_scores: late-join penalty column ──────────────────────────────────────
-- Late joiners get one flat 99-pt row per missed 2nd Chance GW, stored in
-- gw_scores under the separate season key '<season>-2C' (so no main-game page
-- or ranking can see them). Default 0 means every existing row is unaffected.
alter table gw_scores add column if not exists late_pen_pts int not null default 0;

-- ── Check before first run ───────────────────────────────────────────────────
-- Backend/tasks/score_second_chance.py writes teams / gw_scores /
-- team_gw_selections under season = '2026/27-2C'. If any of those tables has a
-- FOREIGN KEY on `season` (e.g. to a `seasons` table) that value must exist
-- there first. This lists any such constraint; no rows = nothing to do.
select conrelid::regclass as tbl, conname, pg_get_constraintdef(oid) as def
from pg_constraint
where contype = 'f'
  and conrelid::regclass::text in ('gw_scores','team_gw_selections','teams')
  and pg_get_constraintdef(oid) ilike '%season%';
