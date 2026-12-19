# Project brief

Where the Naukri Job Assistant stands, what has not been tried for real, and what to build next.
Last updated 15 Dec 2026. Version 2.1.0.

## Where it stands

Version 2.1.0 waits out Gemini's per-minute limit, applies to the best matches first, remembers low
matches, reports a failed profile refresh, can run every day while closed, and adds a ChromeOS package.
GitHub builds and tries the installers on every push, and publishes them when a version tag is pushed.

| Quality gate | Status | Evidence or gap |
|---|---|---|
| No false "applied" results | Partly | Passes on test pages written by hand. Needs real saved Naukri pages. |
| Every answer comes from a confirmed fact | Partly | Prompt rules plus strict checks on numbers and options. No per-answer proof yet. |
| A crash loses nothing and never applies twice | Pass | Process killed at every step of a run against the stand-in Naukri. |
| Stop within 2 s, 1,000 jobs open within 1 s | Pass | Stop 0.3 to 1.7 s; 1,000 jobs open in 0.54 s. Stop takes 3 to 7 s on a heavily loaded PC. |
| WCAG 2.2 AA, keyboard and screen reader | Nearly | No automatic findings; keyboard checked on every page. Not tried with a screen reader. |
| No secrets in plain text; scans pass | Pass | Cookies encrypted on disk, history scanned, no known vulnerable packages. |
| Reviewed; CI green; core coverage 80% or more | Nearly | 114 tests pass, 84% core coverage. CI runs for the first time on push. No second reviewer yet. |
| Signed build, locked packages, install tested | Not met | Packages locked. No signing certificate, Clean install tried by GitHub on every push. |

## Never tried for real

- Logging in and running against the real Naukri site, in dry run or live.
- Real Gemini answers, real summary emails, a real update from a GitHub release.
- Upgrading and uninstalling on a clean PC.
- The ChromeOS package on a real Chromebook. It is only tried on the same Linux, Debian 12 and 13.
- A daily run started by Windows or Linux itself. Tests check the command and the settings, not the clock.
- Which job wins when Naukri's search page shows key skills: its layout was not checked against the live site.

## Next: test with the owner's account

1. The owner closes any other copy of the app and logs in themselves (Dashboard, "Naukri session").
2. Dry run: check each job's result and reason, and that nothing was submitted.
3. With the owner's yes, a live run capped at 2 jobs; compare the app's results with Naukri's
   Applied Jobs page.
4. Check every feature listed in the README works as described, and report the behaviour.

The owner's saved profile has no current salary, expected salary or notice period, so jobs that
ask for them are skipped until those are filled in.

## Then: new features

Each one keeps the core workflow and the safety rules in `CLAUDE.md`. Build them in this order:
the first gives the others reliable data.

1. **Live status from Naukri.** Read Naukri's Applied Jobs page and update each application's stage
   (applied, viewed, shortlisted, rejected). This also settles "Not confirmed" applications.
   Done when: a sync updates stages without ever adding a job Naukri does not list.
2. **Scheduled background runs.** Built in 2.1.0 (Automation page, "Run every day"). Left to do: see one
   start by itself on the owner's PC and on a Chromebook.
3. **NVite matching and auto-apply.** Read NVites (recruiter invitations), score each against the
   resume, skip those below the match threshold, and apply to the rest through the normal flow.
   Done when: every NVite gets a score and a reason, and only matching ones are applied to.
4. **Resume tailored per job.** Produce a version of the resume adjusted to the job's key skills,
   using only facts already in the resume. The owner reviews or approves the rule before it is used.
   Done when: no tailored resume contains a skill or fact missing from the original.
5. **Interview preparation kit.** For jobs at the interview stage, generate likely questions and
   notes from the job description and resume.
6. **Apply on company sites.** Open the company's application page, sign up (Google sign-in first,
   otherwise Naukri details), fill the form and submit. Each new account needs the owner's yes, and
   passwords and codes stay with the owner. Done when: a company-site application is either
   submitted and recorded, or left for the owner with a clear reason.

## Before sharing with other job seekers

- A code-signing certificate, so Windows does not warn on install.
- Build the installer and test install, upgrade and uninstall on a clean PC.
- A screen reader pass (NVDA) over every page.
- Saved copies of real Naukri pages for the "no false applied" tests.
