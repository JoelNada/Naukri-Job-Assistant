-- Naukri Job Assistant: cloud accounts and synced history (hybrid design).
-- The browser automation stays on each user's PC. The cloud keeps the account, settings and job history
-- so they follow the user between PCs. Naukri sessions and AI keys never leave the PC.
-- Every table is private to its owner through row level security (auth.uid() = user_id).

create extension if not exists pgcrypto;

-- One row per registered user, created automatically at sign-up.
create table public.profiles (
  user_id uuid primary key references auth.users (id) on delete cascade,
  full_name text not null default '' check (length(full_name) <= 200),
  total_experience text not null default '' check (length(total_experience) <= 50),
  current_ctc text not null default '' check (length(current_ctc) <= 50),
  expected_ctc text not null default '' check (length(expected_ctc) <= 50),
  notice_period text not null default '' check (length(notice_period) <= 100),
  current_location text not null default '' check (length(current_location) <= 100),
  preferred_locations text not null default '' check (length(preferred_locations) <= 300),
  willing_to_relocate text not null default '' check (length(willing_to_relocate) <= 50),
  skills text not null default '' check (length(skills) <= 2000),
  additional_notes text not null default '' check (length(additional_notes) <= 2000),
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

-- What each user pays for. Kept apart from the profile because users may only read it: there is no policy
-- that lets them add, change or delete a row, so only the service can.
create table public.subscriptions (
  user_id uuid primary key references auth.users (id) on delete cascade,
  plan text not null default 'free' check (plan in ('free', 'pro')),
  updated_at timestamptz not null default now()
);
alter table public.subscriptions enable row level security;
alter table public.subscriptions force row level security;
revoke insert, update, delete, truncate on public.subscriptions from anon, authenticated;
create policy own_row_select on public.subscriptions for select to authenticated using ((select auth.uid()) = user_id);

create table public.search_settings (
  user_id uuid primary key references auth.users (id) on delete cascade,
  search_queries text[] not null default '{}' check (cardinality(search_queries) <= 30),
  target_locations text[] not null default '{}' check (cardinality(target_locations) <= 30),
  experience_years smallint not null default 0 check (experience_years between 0 and 50),
  freshness_value smallint not null default 48 check (freshness_value between 1 and 720),
  freshness_unit text not null default 'hours' check (freshness_unit in ('hours', 'days')),
  max_pages_per_query smallint not null default 3 check (max_pages_per_query between 1 and 20),
  daily_cap smallint not null default 35 check (daily_cap between 1 and 200),
  resume_match_filter_enabled boolean not null default false,
  resume_match_threshold smallint not null default 65 check (resume_match_threshold between 0 and 100),
  updated_at timestamptz not null default now()
);

-- One row per job the app handled or the user added. Naukri job id is unique per user, so a job is never
-- applied to twice even across two PCs.
create table public.applications (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references auth.users (id) on delete cascade,
  naukri_job_id text,
  title text not null check (length(title) <= 300),
  company text not null check (length(company) <= 300),
  url text not null default '' check (url = '' or url ~ '^https?://'),
  query text not null default '',
  status text not null check (status in ('applied', 'unconfirmed', 'dry_run', 'already_applied_on_site', 'skipped_external',
    'skipped_low_match', 'skipped_unknown_question', 'ai_limit', 'blocked', 'failed', 'manual')),
  reason text not null default '' check (length(reason) <= 1000),
  match_score smallint check (match_score between 0 and 100),
  stage text check (stage in ('saved', 'applied', 'under_review', 'interview', 'offer', 'rejected')),
  interview_at timestamptz,
  description text not null default '' check (length(description) <= 4000),
  prep jsonb,
  manual boolean not null default false,
  seen_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  unique (user_id, naukri_job_id)
);
create index applications_user_seen on public.applications (user_id, seen_at desc);
create index applications_user_stage on public.applications (user_id, stage) where stage is not null;

-- Stage history, for analytics.
create table public.application_events (
  id bigint generated always as identity primary key,
  application_id uuid not null references public.applications (id) on delete cascade,
  user_id uuid not null references auth.users (id) on delete cascade,
  stage text not null check (stage in ('saved', 'applied', 'under_review', 'interview', 'offer', 'rejected')),
  source text not null default 'user' check (source in ('app', 'user', 'naukri_sync')),
  at timestamptz not null default now()
);
create index application_events_application on public.application_events (application_id);

create table public.runs (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references auth.users (id) on delete cascade,
  device_id text not null default '' check (length(device_id) <= 100),
  started_at timestamptz not null,
  finished_at timestamptz,
  dry_run boolean not null,
  status text not null check (status in ('running', 'completed', 'stopped', 'failed')),
  scanned integer not null default 0 check (scanned >= 0),
  counts jsonb not null default '{}'
);
create index runs_user_started on public.runs (user_id, started_at desc);

-- Private to each user: read and write only their own rows. No table is readable by anyone else.
do $$
declare t text;
begin
  foreach t in array array['profiles', 'search_settings', 'applications', 'application_events', 'runs'] loop
    execute format('alter table public.%I enable row level security', t);
    execute format('alter table public.%I force row level security', t);
    execute format('create policy own_rows_select on public.%I for select to authenticated using ((select auth.uid()) = user_id)', t);
    execute format('create policy own_rows_insert on public.%I for insert to authenticated with check ((select auth.uid()) = user_id)', t);
    execute format('create policy own_rows_update on public.%I for update to authenticated using ((select auth.uid()) = user_id) with check ((select auth.uid()) = user_id)', t);
    execute format('create policy own_rows_delete on public.%I for delete to authenticated using ((select auth.uid()) = user_id)', t);
  end loop;
end $$;

-- Create the profile, settings and free plan rows when someone signs up.
create function public.handle_new_user() returns trigger
language plpgsql security definer set search_path = '' as $$
begin
  insert into public.profiles (user_id) values (new.id);
  insert into public.search_settings (user_id) values (new.id);
  insert into public.subscriptions (user_id) values (new.id);
  return new;
end $$;
create trigger on_auth_user_created after insert on auth.users
  for each row execute function public.handle_new_user();

-- Resumes: a private storage bucket where each user can only reach files under their own folder.
insert into storage.buckets (id, name, public, file_size_limit, allowed_mime_types)
values ('resumes', 'resumes', false, 5242880,
        array['application/pdf', 'application/vnd.openxmlformats-officedocument.wordprocessingml.document', 'text/plain'])
on conflict (id) do nothing;
create policy resumes_own_folder on storage.objects for all to authenticated
  using (bucket_id = 'resumes' and (storage.foldername(name))[1] = (select auth.uid())::text)
  with check (bucket_id = 'resumes' and (storage.foldername(name))[1] = (select auth.uid())::text);
