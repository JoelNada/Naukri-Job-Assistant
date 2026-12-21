-- Checks who may read and change what. Run on an empty Postgres:
--   psql -v ON_ERROR_STOP=1 -f supabase/tests/access.sql
-- Supabase's own parts are replaced by the few pieces the migration uses. Nothing is kept.

begin;
create role anon;
create role authenticated;
create schema auth;
create table auth.users (id uuid primary key, email text, email_confirmed_at timestamptz);
create table auth.identities (user_id uuid references auth.users (id), provider text, identity_data jsonb);
create function auth.uid() returns uuid language sql stable as $$ select nullif(current_setting('app.user_id', true), '')::uuid $$;
create schema storage;
create table storage.buckets (id text primary key, name text, public boolean, file_size_limit bigint, allowed_mime_types text[]);
create table storage.objects (id bigint generated always as identity, bucket_id text, name text);
alter table storage.objects enable row level security;
create function storage.foldername(name text) returns text[] language sql immutable as $$ select (string_to_array(name, '/'))[1:array_length(string_to_array(name, '/'), 1) - 1] $$;
-- Supabase gives signed-in users every right on new tables, so only row level security protects the rows.
grant usage on schema public, auth, storage to anon, authenticated;
alter default privileges in schema public grant all on tables to anon, authenticated;
alter default privileges in schema public grant all on sequences to anon, authenticated;
grant all on storage.objects to authenticated;

\ir ../migrations/0001_accounts_and_history.sql
\ir ../migrations/0002_multi_portal.sql
\ir ../migrations/0003_installs_and_admin.sql

insert into auth.users values ('00000000-0000-0000-0000-00000000000a'), ('00000000-0000-0000-0000-00000000000b');

-- Runs a statement and returns how many rows it reached, or -1 when it was refused.
create function pg_temp.reached(statement text) returns bigint language plpgsql as $$
declare n bigint;
begin
  execute statement;
  get diagnostics n = row_count;
  return n;
exception when insufficient_privilege or check_violation or unique_violation then return -1;
end $$;

set local role authenticated;
set local app.user_id = '00000000-0000-0000-0000-00000000000a';

do $$
declare me constant text := '00000000-0000-0000-0000-00000000000a'; other constant text := '00000000-0000-0000-0000-00000000000b'; t text;
begin
  assert (select plan from public.subscriptions) = 'free', 'a new user starts on the free plan and sees only their own';

  -- No way to get Pro by yourself.
  assert pg_temp.reached('update public.subscriptions set plan = ''pro''') = -1, 'a user changed their plan';
  assert pg_temp.reached('delete from public.subscriptions') = -1, 'a user deleted their plan';
  assert pg_temp.reached(format('insert into public.subscriptions (user_id, plan) values (%L, ''pro'')', me)) = -1, 'a user added a plan';
  assert pg_temp.reached(format('insert into public.subscriptions (user_id, plan) values (%L, ''pro'') on conflict (user_id) do update set plan = ''pro''', me)) = -1, 'a user replaced their plan';
  -- Deleting the profile and adding it again was the old way in.
  assert pg_temp.reached('delete from public.profiles') = 1, 'users may delete their own profile';
  assert pg_temp.reached(format('insert into public.profiles (user_id) values (%L)', me)) = 1, 'users may add their own profile';
  assert (select plan from public.subscriptions) = 'free', 'a new profile changed the plan';

  -- Everything else is the owner's alone.
  foreach t in array array['profiles', 'search_settings'] loop
    assert pg_temp.reached(format('select * from public.%I', t)) = 1, t || ' shows other rows';
    assert pg_temp.reached(format('update public.%I set updated_at = now() where user_id = %L', t, other)) = 0, t || ' lets others change rows';
    assert pg_temp.reached(format('update public.%I set user_id = %L', t, other)) = -1, t || ' lets a row be given away';
  end loop;
  assert pg_temp.reached(format('insert into public.applications (user_id, platform, external_job_id, title, company, status) values (%L, ''naukri'', ''101'', ''Dev'', ''Acme'', ''applied'')', me)) = 1, 'users may add Naukri applications';
  assert pg_temp.reached(format('insert into public.applications (user_id, platform, external_job_id, title, company, status) values (%L, ''foundit'', ''101'', ''Dev'', ''Acme'', ''skipped_cross_portal_duplicate'')', me)) = 1, 'same external_job_id on another portal is allowed';
  assert pg_temp.reached(format('insert into public.applications (user_id, platform, external_job_id, title, company, status) values (%L, ''naukri'', ''101'', ''Dev'', ''Acme'', ''applied'')', me)) = -1, 'duplicate (user, platform, external_job_id) must fail';
  assert pg_temp.reached(format('insert into public.applications (user_id, platform, external_job_id, title, company, status) values (%L, ''unknown'', ''102'', ''Dev'', ''Acme'', ''applied'')', me)) = -1, 'unknown portal must be rejected';
  assert pg_temp.reached(format('insert into public.applications (user_id, title, company, status) values (%L, ''Dev'', ''Acme'', ''applied'')', other)) = -1, 'users may write for others';
  assert pg_temp.reached('update public.search_settings set enabled_portals = array[''naukri'', ''foundit'']') = 1, 'users may enable valid portals';
  assert pg_temp.reached('update public.search_settings set enabled_portals = array[''unknown'']') = -1, 'invalid enabled_portals must be rejected';
  assert pg_temp.reached(format('insert into storage.objects (bucket_id, name) values (''resumes'', ''%s/cv.pdf'')', me)) = 1, 'users may keep a resume';
  assert pg_temp.reached(format('insert into storage.objects (bucket_id, name) values (''resumes'', ''%s/cv.pdf'')', other)) = -1, 'users may write to other folders';
end $$;

reset role;
do $$ begin
  update public.subscriptions set plan = 'pro' where user_id = '00000000-0000-0000-0000-00000000000a';
  assert found, 'the service can change a plan';
end $$;

-- Install counts: any copy may report, nobody but a builder with a confirmed Gmail may read.
update auth.users set email = 'builder@example.com', email_confirmed_at = now() where id = '00000000-0000-0000-0000-00000000000b';
insert into public.admins (email_sha256, name) values (encode(sha256(convert_to('builder@example.com', 'UTF8')), 'hex'), 'Builder');
-- User a signs up with email and a builder's address, but has no Google identity: not an admin.
update auth.users set email = 'builder@example.com', email_confirmed_at = now() where id = '00000000-0000-0000-0000-00000000000a';
set local role anon;
set local app.user_id = '';
do $$ begin
  assert public.report_install('00000000-0000-0000-0000-0000000000c1', '2.2.0', 'Windows 11', true, 'install'), 'a copy may report in';
  assert pg_temp.reached('select * from public.installs') = 0, 'an anonymous copy reads installs';
  assert pg_temp.reached('select * from public.install_events') = 0, 'an anonymous copy reads events';
  assert pg_temp.reached('insert into public.install_events (install_id, kind) values (''00000000-0000-0000-0000-0000000000c1'', ''run'')') = -1, 'a copy writes events directly';
  assert public.report_install('00000000-0000-0000-0000-0000000000c1', '2.2.0', 'Windows 11', true, 'run', '{"applied": 3, "skipped": 2}'), 'a copy reports a run';
  begin
    perform public.report_install('00000000-0000-0000-0000-0000000000c1', '2.2.0', 'Windows 11', true, 'run', '{"applied": "lots"}');
    assert false, 'a run with text counts was stored';
  exception when raise_exception then null;
  end;
  begin
    perform public.report_install('00000000-0000-0000-0000-0000000000c1', '2.2.0', 'Windows 11', true, 'run', '{"applied": 99999999}');
    assert false, 'a run with a huge count was stored';
  exception when raise_exception then null;
  end;
end $$;
set local role authenticated;
set local app.user_id = '00000000-0000-0000-0000-00000000000a';
do $$ begin
  assert pg_temp.reached('select * from public.installs') = 0, 'an email sign-up with a builder address reads installs';
  assert pg_temp.reached('select * from public.admins') = 0, 'an ordinary user reads the admin list';
end $$;
reset role;
insert into auth.identities values ('00000000-0000-0000-0000-00000000000b', 'google', '{"email": "builder@example.com", "email_verified": true}');
set local role authenticated;
set local app.user_id = '00000000-0000-0000-0000-00000000000b';
do $$ begin
  assert pg_temp.reached('select * from public.installs') = 1, 'a builder reads installs';
  assert (select installs from public.admin_overview) = 1, 'a builder reads the totals';
  assert (select applied_7d from public.admin_overview) = 3, 'a builder reads the applied total';
end $$;
reset role;
update auth.users set email_confirmed_at = null where id = '00000000-0000-0000-0000-00000000000b';
set local role authenticated;
do $$ begin
  assert pg_temp.reached('select * from public.installs') = 0, 'an unconfirmed address counts as a builder';
end $$;
reset role;
rollback;
\echo All access checks passed
