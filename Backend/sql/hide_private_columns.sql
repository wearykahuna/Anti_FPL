-- Keep private columns in the database but out of reach of the public key.
-- Run in the Supabase SQL editor ONLY AFTER both sites are live with pages that
-- no longer ask for these columns. An old page that still asks for `manager`
-- would get an error, and its table would stop loading.
-- Safe to re-run.
--
-- How it works: the public key (role `anon`) normally may read every column.
-- This takes that away and gives it back column by column, leaving out:
--   teams.manager                      manager names
--   mini_leagues.admin_code            lets someone manage the league
--   mini_leagues.admin_team_id, payment_status, stripe_session_id
-- The backend uses the service role key, so it still sees everything.
--
-- NOTE: a column ADDED LATER to either table is hidden from the site until it
-- is added to the matching grant below and this file is run again.

begin;

revoke select on table teams from anon, authenticated;
grant select (id, season, team_id, team_name, eligible, chips_history,
              fpl_joined_at, anti_joined_at, created_at, updated_at)
  on table teams to anon, authenticated;

revoke select on table mini_leagues from anon, authenticated;
grant select (id, season, name, invite_code, created_at, updated_at)
  on table mini_leagues to anon, authenticated;

commit;

-- ── Check ───────────────────────────────────────────────────────────────────
-- Lists what the public key may read. `manager` and `admin_code` should be missing.
select table_name, string_agg(column_name, ', ' order by column_name) as public_columns
from information_schema.column_privileges
where grantee = 'anon' and privilege_type = 'SELECT'
  and table_name in ('teams','mini_leagues')
group by table_name;
