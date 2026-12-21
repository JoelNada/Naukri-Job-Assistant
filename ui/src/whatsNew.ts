import type { PageId } from "./api";

export interface TourStep {
  page: PageId;
  /** Matches a `data-tour` attribute on that page. */
  target: string;
  title: string;
  /** Where this was, or how it worked, in the previous version. Leave out for something entirely new. */
  before?: string;
  now: string;
}
interface Release {
  version: string;
  summary: string;
  steps: TourStep[];
}

/** Newest first. Add an entry for each release that changes something users will notice. */
export const RELEASES: Release[] = [
  {
    version: "2.3.0",
    summary: "The app has a cleaner, calmer look, and your applications are easier to sort, search and update. Your settings and job history came with you.",
    steps: [
      {
        page: "dashboard",
        target: "automation",
        title: "A cleaner dashboard",
        before: "More panels and details on one page.",
        now: "The dashboard shows only what you need to run the app. The sidebar opens when you point at it.",
      },
      {
        page: "applications",
        target: "applications",
        title: "Sort, search and update in one table",
        now: "Click a column to sort it, and change a job's stage from the dropdown in its row.",
      },
      {
        page: "settings",
        target: "settings",
        title: "Email has its own tab",
        before: "Mail-server settings with an app password.",
        now: "Summary emails now go through your own Gmail, once Gmail sign-in is available in your copy.",
      },
    ],
  },
  {
    version: "2.1.0",
    summary: "Your daily applications now go to the jobs that match you best, the app uses your Gemini key more carefully, and it can run by itself every day.",
    steps: [
      {
        page: "dashboard",
        target: "search",
        title: "Best matches first",
        before: "Applied to jobs in the order Naukri listed them, and checked low matches again on every run.",
        now: "Jobs are put in order first, so your daily limit goes to the best ones. Scores are remembered until your resume changes.",
      },
      {
        page: "automation",
        target: "daily",
        title: "Run every day by itself",
        now: "Choose a time here. It works while the app is closed, and only checks jobs unless you allow live applying.",
      },
    ],
  },
  {
    version: "2.0.0",
    summary: "The app has a new look, and everything you need to run it is now on one page. Your settings and job history came with you.",
    steps: [
      {
        page: "dashboard",
        target: "automation",
        title: "Start and stop from here",
        before: "Buttons and switches on the Dashboard & Run tab.",
        now: "One panel starts, stops and shows today's limit. Dry run checks jobs without applying.",
      },
      {
        page: "dashboard",
        target: "search",
        title: "Search & limits is on the dashboard",
        before: "A separate tab.",
        now: "Choose keywords, cities, job age and your daily limit at the bottom of this page.",
      },
      {
        page: "dashboard",
        target: "pipeline",
        title: "Follow every application",
        now: "Move a job from Saved to Offer using the menu at the end of its row. Click a stage to see the jobs in it.",
      },
      {
        page: "discover",
        target: "external",
        title: "Jobs that need you",
        before: "Jobs on company sites were only marked as skipped.",
        now: "They collect here. Open one, apply, then press I applied to track it.",
      },
      {
        page: "automation",
        target: "history",
        title: "See what each run did",
        before: "Only the log of the current run.",
        now: "Every run is listed with its results. The full log is below.",
      },
      {
        page: "settings",
        target: "settings",
        title: "Profile, Gemini AI and email together",
        before: "Separate tabs, with your key and password saved in a file.",
        now: "Two tabs under Settings. Your key and password are kept in Windows Credential Manager.",
      },
    ],
  },
];

const parts = (version: string) => version.split(".").map(Number);
export function isNewer(a: string, b: string): boolean {
  const [x, y] = [parts(a), parts(b)];
  const i = x.findIndex((n, at) => n !== y[at]);
  return i >= 0 && x[i] > y[i];
}

/** Everything that changed after `version`, so someone who skipped a release still sees all of it. */
export const releasesSince = (version: string) => RELEASES.filter((release) => isNewer(release.version, version));
