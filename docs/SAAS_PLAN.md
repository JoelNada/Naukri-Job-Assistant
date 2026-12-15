# Going public: accounts and sync with Supabase

Decided 12 Dec 2026: a hybrid app. Searching and applying keep running on each user's PC, in the app's own
browser profile. A Supabase project adds accounts and keeps settings and job history in the cloud.

## What stays on the PC, what goes to the cloud

| Stays on the PC | Goes to Supabase |
|---|---|
| Naukri login session (browser profile) | Account (email or Google sign-in) |
| Gemini API key, email app password (Windows Credential Manager) | Profile, search settings |
| The browser automation itself | Job history, stages, interview preparation, run history |
| | Resume file (private bucket, one folder per user) |

Keys never leave the PC, so a breach of the cloud database cannot expose them or anyone's Naukri account.

## Steps

1. **Create the project (owner).** Free Supabase project, region Mumbai. Copy the Project URL and the
   publishable (anon) key. Never put the service role key in the app.
2. **Apply the schema.** `supabase/migrations/0001_accounts_and_history.sql`. Every table is private to its
   owner through row level security; checked on Postgres 16: a second user sees none of the first user's rows,
   cannot write rows for them, and cannot change their own plan (it is in its own table, `subscriptions`, which they can only read).
3. **Sign-in in the app.** Supabase Auth with email magic link and Google. The app opens the system browser
   (PKCE flow) and receives the session on a localhost redirect. The refresh token goes in Credential Manager,
   like the other secrets. Settings page gets "Signed in as ..." and Sign out.
4. **Sync.** The local JSON history stays the source the run writes to (it is crash-safe). After each save,
   a background sync pushes changed jobs and runs to Supabase (upsert on user_id + naukri_job_id) and pulls
   changes made on another PC. Offline is fine: it catches up later. Conflicts: the newer stage change wins;
   an "applied" record is never downgraded.
5. **First sign-in moves existing history up**, once, after the user agrees.
6. **Account controls.** Export my data, delete my account (cascades every table and the resume folder).
7. **Before launch.** Code-signing certificate, signed releases with checksums, privacy policy (DPDP Act 2023),
   rate limits on sign-in (Supabase Auth settings), email provider for magic links.

## Not built yet

Steps 3 to 7. Step 3 needs the Project URL and publishable key from step 1.
