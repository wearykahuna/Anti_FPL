-- Keep private mini-league columns in the database but out of reach of the
-- public key. Run in the Supabase SQL editor. Safe to re-run.
--
-- How it works: the public key (role `anon`) normally may read every column.
-- This takes that away for mini_leagues and gives it back column by column,
-- leaving out:
--   admin_code                         lets someone manage the league
--   admin_team_id, payment_status, stripe_session_id
-- The backend uses the service role key, so it still sees everything.
--
-- teams is fully readable: manager names are shown on the site. (An earlier
-- version of this file hid teams.manager; the first statement undoes that.)
--
-- NOTE: a column ADDED LATER to mini_leagues is hidden from the site until it
-- is added to the grant below and this file is run again.

begin;

grant select on table teams to anon, authenticated;

revoke select on table mini_leagues from anon, authenticated;
grant select (id, season, name, invite_code, created_at, updated_at)
  on table mini_leagues to anon, authenticated;

commit;

-- ── Check ───────────────────────────────────────────────────────────────────
-- Lists what the public key may read: teams should include `manager`;
-- mini_leagues should NOT include `admin_code`.
select table_name, string_agg(column_name, ', ' order by column_name) as public_columns
from information_schema.column_privileges
where grantee = 'anon' and privilege_type = 'SELECT'
  and table_name in ('teams','mini_leagues')
group by table_name;
