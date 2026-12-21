-- Naukri Job Assistant: install counts and the creator's admin page.
-- Each copy of the app reports in through the `report_install` function with the publishable key.
-- It sends counts only (version, Windows version, runs and how many jobs each status got). Never job titles,
-- companies, resumes, keys or Naukri details. Only accounts listed in `admins` can read any of it.

-- The app's builders, by the SHA-256 of their Gmail address (the same list as core/admins.py).
--   insert into public.admins (email_sha256, name) values ('<python -m core.admins you@gmail.com>', 'Name');
create table public.admins (
  email_sha256 text primary key check (email_sha256 ~ '^[0-9a-f]{64}$'),
  name text not null default '' check (length(name) <= 60)
);

-- One row per copy of the app. install_id is a random id made on first start and kept on the PC.
create table public.installs (
  install_id uuid primary key,
  user_id uuid references auth.users (id) on delete set null, -- set once the user signs in
  app_version text not null check (length(app_version) <= 20),
  windows text not null default '' check (length(windows) <= 40),
  gmail_connected boolean not null default false,
  first_seen timestamptz not null default now(),
  last_seen timestamptz not null default now(),
  blocked boolean not null default false -- the creator can switch a copy off
);
create index installs_last_seen on public.installs (last_seen desc);

-- What happened, one row per event: install, gmail_connected, run, problem, update.
create table public.install_events (
  id bigint generated always as identity primary key,
  install_id uuid not null references public.installs (install_id) on delete cascade,
  kind text not null check (kind in ('install', 'gmail_connected', 'run', 'problem', 'update')),
  at timestamptz not null default now(),
  -- For runs: {"applied": 12, "unconfirmed": 1, "ai_limit": 3, ...}. For problems: {"problem": "session_expired"}.
  detail jsonb not null default '{}' check (pg_column_size(detail) <= 2000)
);

-- A run's counts are whole numbers from 0 to 10000; a problem is one short word. Nothing else is accepted,
-- so a copy cannot store text or huge numbers that would break the admin totals.
create or replace function public.valid_event_detail(kind text, detail jsonb) returns boolean
language sql immutable set search_path = public as $$
  select jsonb_typeof(detail) = 'object' and case
    when kind = 'problem' then
      (select bool_and(key = 'problem' and jsonb_typeof(value) = 'string' and (value #>> '{}') ~ '^[a-z_]{1,40}$')
       from jsonb_each(detail))
    else
      (select bool_and(key ~ '^[a-z_]{1,30}$' and jsonb_typeof(value) = 'number'
                       and (value #>> '{}') ~ '^[0-9]{1,5}$' and (value #>> '{}')::int <= 10000)
       from jsonb_each(detail))
  end is not false
$$;
alter table public.install_events add constraint install_events_detail_valid check (public.valid_event_detail(kind, detail));
create index install_events_at on public.install_events (at desc);
create index install_events_install on public.install_events (install_id, at desc);

-- Messages and the release the creator publishes; every copy reads the latest row when it starts.
create table public.release_notices (
  id bigint generated always as identity primary key,
  latest_version text not null,
  minimum_version text not null,
  message text not null default '' check (length(message) <= 500),
  show_message boolean not null default false,
  published_at timestamptz not null default now()
);

alter table public.admins enable row level security;
alter table public.installs enable row level security;
alter table public.install_events enable row level security;
alter table public.release_notices enable row level security;

create or replace function public.is_admin() returns boolean
language sql stable security definer set search_path = public as $$
  -- Only a confirmed address counts, so nobody can claim a builder's Gmail without owning it.
  select exists (
    select 1
    from auth.users u
    join public.admins a on a.email_sha256 = encode(sha256(convert_to(lower(u.email), 'UTF8')), 'hex')
    where u.id = auth.uid() and u.email_confirmed_at is not null
      -- And Google itself vouches for that address, so an email sign-up with a builder's address is not enough.
      and exists (
        select 1 from auth.identities i
        where i.user_id = u.id and i.provider = 'google'
          and lower(i.identity_data ->> 'email') = lower(u.email)
          and coalesce((i.identity_data ->> 'email_verified')::boolean, false)
      )
  )
$$;

create policy "admins read admins" on public.admins for select using (public.is_admin());
create policy "admins read installs" on public.installs for select using (public.is_admin());
create policy "admins block installs" on public.installs for update using (public.is_admin()) with check (public.is_admin());
create policy "admins read events" on public.install_events for select using (public.is_admin());
create policy "everyone reads notices" on public.release_notices for select using (true);
create policy "admins publish notices" on public.release_notices for insert with check (public.is_admin());

-- The only way an app copy can write: one call per event, validated here. No table is writable directly.
create or replace function public.report_install(
  p_install_id uuid, p_version text, p_windows text, p_gmail boolean, p_kind text, p_detail jsonb default '{}'
) returns boolean -- false tells the app it has been switched off
language plpgsql security definer set search_path = public as $$
declare
  is_blocked boolean;
  recent int;
begin
  if p_kind not in ('install', 'gmail_connected', 'run', 'problem', 'update') then
    raise exception 'unknown event';
  end if;
  if not public.valid_event_detail(p_kind, coalesce(p_detail, '{}')) then
    raise exception 'event details must be counts';
  end if;
  -- Rate limit: at most 60 events per install per hour.
  select count(*) into recent from install_events where install_id = p_install_id and at > now() - interval '1 hour';
  if recent >= 60 then
    return true;
  end if;
  insert into installs (install_id, user_id, app_version, windows, gmail_connected)
  values (p_install_id, auth.uid(), left(p_version, 20), left(coalesce(p_windows, ''), 40), coalesce(p_gmail, false))
  on conflict (install_id) do update set
    last_seen = now(),
    app_version = excluded.app_version,
    windows = excluded.windows,
    gmail_connected = excluded.gmail_connected,
    -- The account is linked once and never moved to another one.
    user_id = coalesce(installs.user_id, auth.uid())
  returning blocked into is_blocked;
  insert into install_events (install_id, kind, detail) values (p_install_id, p_kind, coalesce(p_detail, '{}'));
  return not is_blocked;
end $$;

revoke all on function public.report_install from public;
grant execute on function public.report_install to anon, authenticated;

-- The admin page's numbers in one call.
create or replace view public.admin_overview with (security_invoker = true) as
select
  (select count(*) from installs) as installs,
  (select count(*) from installs where last_seen > now() - interval '7 days') as active_7d,
  (select count(*) from installs where last_seen between now() - interval '14 days' and now() - interval '7 days') as active_previous_7d,
  (select count(*) from installs where first_seen > now() - interval '7 days') as new_7d,
  (select count(*) from installs where gmail_connected) as gmail,
  (select coalesce(sum((detail ->> 'applied')::bigint), 0) from install_events
   where kind = 'run' and jsonb_typeof(detail -> 'applied') = 'number' and at > now() - interval '7 days') as applied_7d;
