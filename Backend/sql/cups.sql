-- antifpl cups: the three tables behind the elimination and knockout cups.
-- Run once in the Supabase SQL editor. Safe to re-run: nothing that already
-- exists is changed, and the old table in step 1 is only dropped if it is empty.
--
-- Written ONLY by Backend/tasks/run_cups.py (service role key). The site reads
-- them with the public key, so each table gets public READ and no public write.

begin;

-- ── 1. Remove the old, empty cup_fixtures table ─────────────────────────────
-- An earlier cup design left a cup_fixtures table (with a `season` column and
-- no `cup_id`). It has never had rows. This drops it ONLY if it is that old
-- shape AND empty; if it has rows, the whole script stops and changes nothing.
do $$
declare n bigint;
begin
  if exists (select 1 from information_schema.columns
             where table_schema = 'public' and table_name = 'cup_fixtures' and column_name = 'season')
     and not exists (select 1 from information_schema.columns
             where table_schema = 'public' and table_name = 'cup_fixtures' and column_name = 'cup_id') then
    execute 'select count(*) from public.cup_fixtures' into n;
    if n > 0 then
      raise exception 'The old cup_fixtures table has % rows. Nothing was changed. Check them first.', n;
    end if;
    execute 'drop table public.cup_fixtures';
    raise notice 'Dropped the old, empty cup_fixtures table.';
  end if;
end $$;

-- ── 2. cups: one row per cup ────────────────────────────────────────────────
create table if not exists cups (
  id                 bigint generated always as identity primary key,
  season             text   not null,
  competition        text   not null check (competition in ('overall','mini','second_chance')),
  mini_league_id     bigint references mini_leagues(id) on delete cascade,   -- only for 'mini'
  format             text   not null check (format in ('elimination','knockout')),
  status             text   not null default 'open'
                     check (status in ('open','running','finished','cancelled')),
                     -- open: taking entries | running: entries locked | finished | cancelled (< 2 teams)
  start_gw           int,            -- first cup gameweek (set when entries lock)
  final_gw           int    not null default 38,
  lock_gw            int,            -- entries and seeds were taken once this GW was final
  entrants           int,
  schedule           jsonb,          -- elimination: chops per GW | knockout: bracket plan and rounds
  last_confirmed_gw  int,            -- results are confirmed up to and including this GW
  winner_team_id     bigint,
  locked_at          timestamptz,
  created_at         timestamptz not null default now(),
  updated_at         timestamptz not null default now(),
  check ((competition = 'mini') = (mini_league_id is not null)),
  unique nulls not distinct (season, competition, mini_league_id, format)
);

-- ── 3. cup_entries: who is in each cup ──────────────────────────────────────
create table if not exists cup_entries (
  id           bigint generated always as identity primary key,
  cup_id       bigint not null references cups(id) on delete cascade,
  team_id      bigint not null,
  seed         int    not null,      -- league position when entries locked (1 = top)
  status       text   not null default 'alive' check (status in ('alive','out','winner')),
  out_gw       int,                  -- gameweek the team went out
  out_reason   text   check (out_reason in ('eliminated','lost','final','removed')),
  result_pts   int,                  -- the team's score that gameweek (or in the final, for the winner)
  finish_pos   int,                  -- 1 = winner
  created_at   timestamptz not null default now(),
  updated_at   timestamptz not null default now(),
  unique (cup_id, team_id)
);
create index if not exists cup_entries_cup_idx on cup_entries (cup_id);

-- ── 4. cup_fixtures: knockout ties ──────────────────────────────────────────
create table if not exists cup_fixtures (
  id              bigint generated always as identity primary key,
  cup_id          bigint not null references cups(id) on delete cascade,
  round           int    not null,   -- 1 = first round played (the prelim, if there is one)
  round_name      text   not null,   -- 'Preliminary round', 'Last 64', ..., 'Final'
  gw              int    not null,
  slot            int    not null,   -- position in the round, top of the bracket = 0
  home_team_id    bigint not null,   -- always the higher seed
  away_team_id    bigint not null,
  home_seed       int    not null,
  away_seed       int    not null,
  home_pts        int,
  away_pts        int,
  winner_team_id  bigint,
  decided_by      text   check (decided_by in
                  ('score','captain_pts','vice_pts','total_pens_gw','league_position','team_id','walkover')),
  status          text   not null default 'scheduled' check (status in ('scheduled','confirmed')),
  created_at      timestamptz not null default now(),
  updated_at      timestamptz not null default now(),
  unique (cup_id, round, slot)
);
create index if not exists cup_fixtures_cup_idx on cup_fixtures (cup_id);

-- ── 5. Public read, no public write ─────────────────────────────────────────
alter table cups         enable row level security;
alter table cup_entries  enable row level security;
alter table cup_fixtures enable row level security;

drop policy if exists "public read cups" on cups;
create policy "public read cups" on cups for select using (true);
drop policy if exists "public read cup_entries" on cup_entries;
create policy "public read cup_entries" on cup_entries for select using (true);
drop policy if exists "public read cup_fixtures" on cup_fixtures;
create policy "public read cup_fixtures" on cup_fixtures for select using (true);

commit;

-- ── Check ───────────────────────────────────────────────────────────────────
-- Should list the three tables, each with rls_on = true.
select relname as table_name, relrowsecurity as rls_on
from pg_class
where relname in ('cups','cup_entries','cup_fixtures') and relkind = 'r';
