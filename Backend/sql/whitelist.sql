-- whitelist.sql — permanent list of valid Anti FPL teams (run once in the Supabase SQL editor)
-- ---------------------------------------------------------------------------------------------
-- Purpose: a fixed record of every valid team in the overall league (400754) for 2026/27, so
-- future perks / paid features can be granted or withheld by team without depending on the
-- `teams.eligible` flag, which purge_teams.py can flip at any time.
--
-- Privacy: RLS is enabled with NO policies on purpose. The public anon key embedded in the site
-- cannot read or write this table; only the service-role key (backend / SQL editor) can.

create table if not exists whitelist (
  id         bigint generated always as identity primary key,
  team_id    bigint      not null unique,
  team_name  text,
  manager    text,
  source     text        not null default 'overall_2026_27',   -- how/why they were added
  note       text,                                             -- free text: comped, paid, etc.
  added_at   timestamptz not null default now()
);

alter table whitelist enable row level security;

-- Snapshot: every currently eligible team in the overall league. Safe to re-run
-- (existing rows are left alone; only new teams are added).
insert into whitelist (team_id, team_name, manager)
select team_id, team_name, manager
from   teams
where  season = '2026/27'
  and  eligible = true
on conflict (team_id) do nothing;

-- Sanity check: should match the number of teams on the Overall leaderboard.
select count(*) as whitelisted from whitelist;
