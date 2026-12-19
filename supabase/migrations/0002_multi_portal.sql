-- Multi-portal support: generalize Naukri-only columns to (platform, external_job_id)
-- while keeping all existing row level security policies intact.

alter table public.profiles
  add column current_company text not null default '' check (length(current_company) <= 200),
  add column current_title text not null default '' check (length(current_title) <= 200),
  add column work_authorization text not null default '' check (length(work_authorization) <= 150),
  add column linkedin_url text not null default '' check (linkedin_url = '' or linkedin_url ~ '^https?://'),
  add column github_url text not null default '' check (github_url = '' or github_url ~ '^https?://');

alter table public.search_settings
  add column enabled_portals text[] not null default '{naukri}'
    check (
      cardinality(enabled_portals) >= 1
      and enabled_portals <@ array['naukri', 'foundit', 'instahyre', 'cutshort', 'indeed']
    ),
  add column portal_settings jsonb not null default '{}'::jsonb,
  add column cross_portal_dedupe_days smallint not null default 30
    check (cross_portal_dedupe_days between 0 and 365);

alter table public.applications
  add column platform text not null default 'naukri'
    check (platform in ('naukri', 'foundit', 'instahyre', 'cutshort', 'indeed', 'manual')),
  add column external_job_id text,
  add column dedupe_key text not null default '' check (length(dedupe_key) <= 400);

update public.applications
  set platform = case when manual then 'manual' else 'naukri' end,
      external_job_id = naukri_job_id
  where external_job_id is null;

alter table public.applications
  drop constraint if exists applications_user_id_naukri_job_id_key,
  drop constraint if exists applications_status_check;

alter table public.applications
  add constraint applications_status_check check (status in (
    'applied', 'unconfirmed', 'dry_run', 'already_applied_on_site', 'skipped_external',
    'skipped_low_match', 'skipped_unknown_question', 'skipped_cross_portal_duplicate',
    'skipped_filtered', 'ai_limit', 'blocked', 'failed', 'manual'
  )),
  add constraint applications_user_platform_external_key unique (user_id, platform, external_job_id);

create index applications_user_platform_seen
  on public.applications (user_id, platform, seen_at desc);
create index applications_user_dedupe
  on public.applications (user_id, dedupe_key) where dedupe_key <> '';

alter table public.application_events
  drop constraint if exists application_events_source_check,
  add constraint application_events_source_check
    check (source in ('app', 'user', 'naukri_sync', 'portal_sync'));

alter table public.runs
  add column platforms text[] not null default '{naukri}',
  add column by_portal jsonb not null default '{}'::jsonb;
