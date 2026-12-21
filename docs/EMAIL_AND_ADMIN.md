# Gmail summaries, welcome email and the admin page

## What users see

- **First start** opens a sign-in screen (`ui/src/SignIn.tsx`) with **Continue with Google**, which connects
  Gmail. "Continue without signing in" skips it; Gmail can be connected later in Settings.
- **Settings, Email** has one button: **Connect Gmail**. It opens Google's sign-in page in the user's browser.
  The app asks only to send email and to know the account's name and address. It cannot read, change or delete
  mail. The sign-in is kept in Windows Credential Manager, like the Gemini key.
- The first time a Gmail account is connected on a computer, it gets a **welcome email**
  (`ui/emails/Welcome.tsx`).
- After every live run (from the window or from Task Scheduler), the app emails **today's applications**
  (`ui/emails/DailySummary.tsx`): counts, the jobs applied to, ones Naukri did not confirm, company-site jobs to
  apply to by hand, and how many need the user on the Action required page. Practice runs send nothing.
  "Send today's summary now" sends it on demand. A switch turns the emails off; "Send to" can point elsewhere.
  Both emails are responsive: on a phone the columns stack and the stats show two to a row.
- The old mail-server settings (server, port, app password) are gone. Old values are ignored.

## How the React Email templates reach the app

Runs are often started by Task Scheduler with no window and no Node, so the React Email components are rendered
when the app is built: `npm --prefix ui run emails` writes `assets/emails/daily_summary.html` and `welcome.html`
with Jinja placeholders. When a run ends, `core/email_templates.py` fills them (job text is escaped, links must
start with http) and `core/gmail.py` sends them through the Gmail API with their pictures (`assets/emails/images/*.png`, made from
the app's lucide icons at build time) attached inline, so mail apps show them without loading anything from
the web.
To change an email: edit the `.tsx`, run `npm --prefix ui run emails -- --preview`, open
`ui/emails/preview/*.html`, then commit the new `assets/emails/*.html`.

## What the creator must provide

1. **Google Cloud OAuth client (needed for Connect Gmail).**
   - console.cloud.google.com, new project "Naukri Job Assistant".
   - APIs and services, Library: enable **Gmail API**.
   - OAuth consent screen (Google Auth Platform): app name, support email, logo; audience **External**;
     data access: add the scope `.../auth/gmail.send` (plus openid, email, profile).
   - Clients, Create client, type **Desktop app**. Download the JSON and save it as
     `assets/google_oauth_client.json` (kept out of git; the build includes it).
   - While the app is in "Testing", only test users you add (up to 100) can connect, and Google ends their
     sign-in after 7 days, so they must press Connect Gmail again each week. To open it to everyone,
     publish the app and pass Google's verification for the gmail.send scope (it is a "sensitive" scope: needs a
     privacy policy page, a home page and a short video of the sign-in; no paid security audit).
2. **Supabase project (needed for the admin page).** Project URL and publishable key; apply
   `supabase/migrations/0003_installs_and_admin.sql`; add each builder to `public.admins` (see below).

## Telling users about a new version

Every copy finds out about a new GitHub release in three ways:

1. **In the app.** `core/updates.py` asks GitHub for the latest release when the app opens and every 6 hours.
   A newer version shows the update card and an entry under the bell, with a Download button.
2. **In the daily email.** Before the summary is sent, the same check runs; if a newer version is out, the email
   shows a "Version X is out" banner with a Download link. This reaches people who only run from Task Scheduler.
3. **On the admin page.** The Releases box shows how many active installs are on the latest version.

For this to work, publish each release on GitHub (not as a draft or pre-release), tag it like `v2.2.0`, and
attach the installer as `NaukriJobAssistant_Setup.exe`. The app links straight to that file.

## Who can open the admin page

Only the app's builders. The list is in `core/admins.py`. The repository is public, so it holds a fingerprint
(SHA-256) of each builder's Gmail address, not the address. To add an admin:

1. `python -m core.admins someone@gmail.com` prints the fingerprint.
2. Add `"Their name": "<fingerprint>",` to `ADMINS` in `core/admins.py`.
3. In Supabase, SQL editor: `insert into public.admins (email_sha256, name) values ('<fingerprint>', 'Their name');`
4. Release a new version. When they update and connect that Gmail, an **Admin** button appears in the top bar.

To remove someone, delete both lines and release. The button is only a convenience: Supabase checks the same
fingerprint (and that Google confirmed the address) before it returns any admin data.

## Admin page plan

Installs are on separate PCs, so each copy reports to Supabase through one function, `report_install`
(publishable key, rate limited, counts only: version, Windows version, Gmail connected yes/no, run counts,
problem type). No job titles, companies, resumes, keys or Naukri details leave the PC. Tables are readable only by
accounts in `admins`. Checked on Postgres 16: an anonymous copy and an ordinary signed-in user both read zero
rows; the admin reads the totals; a switched-off copy is told so.

The page (`ui/src/AdminPage.tsx`) is a full-screen dashboard with its own dark green sidebar: six key numbers
with trends (users, active users, new installs, runs, success rate, open issues), user growth and activity
(7, 30 or 90 days), system health, quick actions, a users table (search with Ctrl K, filters, CSV export),
users by version, what stops runs, recent activity, issues and alerts, admin tools, announcements, releases
and the admin list. Still to build once Supabase details arrive: the reporting call in the app, admin sign-in,
and reading live data into the page (it shows sample numbers now). Users should be told about the reporting in
the privacy policy, with a switch to turn it off.
