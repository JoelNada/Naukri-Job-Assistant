export type Stage = "saved" | "applied" | "under_review" | "interview" | "offer" | "rejected";
export type PageId = "dashboard" | "discover" | "applications" | "automation" | "interviews" | "analytics" | "settings";

export interface Job {
  id: string;
  platform: string;
  platformLabel: string;
  title: string;
  company: string;
  status: string;
  statusLabel: string;
  stage: Stage | null;
  match: string;
  reason: string;
  seenOn: string;
  appliedOn: string | null;
  interviewAt: string | null;
  hasLink: boolean;
  manual: boolean;
  dismissed?: boolean;
  prep: Prep | null;
}
export interface Prep {
  error?: string;
  summary?: string;
  questions?: { question: string; why: string; points: string[] }[];
  revise?: string[];
  ask?: string[];
  from_description?: boolean;
  made_at: string;
}
export interface Run {
  started_at: string;
  finished_at: string;
  dry_run: boolean;
  status: "completed" | "stopped" | "failed";
  scanned: number;
  counts: Record<string, number>;
  portals?: string[];
}
export interface Activity {
  id: number;
  time: string;
  kind: "info" | "success" | "skip" | "error";
  text: string;
}
export interface PortalCatalogItem {
  id: string;
  name: string;
  discoveryMode: "search" | "feed" | "hybrid";
  loginMode: "playwright" | "plain_browser";
  supportsRefresh: boolean;
  defaultCap: number;
  defaultDelay: [number, number];
  implemented: boolean;
}
export interface PortalSettingOverride {
  daily_cap?: number;
  min_delay_seconds?: number;
  max_delay_seconds?: number;
  enable_profile_refresh?: boolean;
}
export interface SessionInfo {
  logged_in?: boolean;
  checked_at?: string;
}
export interface RefreshInfo {
  ok?: boolean;
  at?: string;
  last_success?: string | null;
}
export interface Status {
  state: "idle" | "running" | "stopping" | "login" | "checking";
  dryRun: boolean;
  message: string;
  activity: Activity[];
  quota: { used: number; cap: number };
  portalQuotas?: Record<string, { used: number; cap: number }>;
  setup: {
    session: SessionInfo;
    sessions?: Record<string, SessionInfo>;
    browser: string | null;
    gemini: boolean;
    /** The last real profile refresh. Empty until one has run. */
    refresh: RefreshInfo;
    refreshes?: Record<string, RefreshInfo>;
    resume: string | null;
  };
  update: { version: string; notes: string[]; canInstall?: boolean } | null;
  updateProgress?: { state: "idle" | "downloading" | "verifying" | "ready" | "installing" | "error"; percent: number; message: string };
  revision: number;
  /** Jobs whose interview preparation is being made now. */
  preparing: string[];
}
export interface AppInfo {
  version: string;
  upgradedFrom: string | null;
  windows: boolean;
  /** Where keys and passwords are kept on this computer. */
  secretStore: string;
}
export interface Kpi {
  value: number;
  previous: number;
}
export interface DayCount {
  date: string;
  count: number;
}
export interface LabelCount {
  label: string;
  count: number;
}
export interface Data {
  revision: number;
  jobs: Job[];
  runs: Run[];
  insights: {
    kpis: Record<"applications" | "interviews" | "offers" | "rejections", Kpi>;
    activity: Record<"7" | "30" | "90", DayCount[]>;
    pipeline: Record<Stage, number>;
    outcomes: LabelCount[];
    keywords: LabelCount[];
    portals?: LabelCount[];
  };
  notices: { page: PageId; text: string }[];
}
export interface AiFallbackProviderOption {
  id: string;
  label: string;
  base_url: string;
  default_model: string;
  needs_key: boolean;
}
export interface Settings {
  enabled_portals: string[];
  portal_settings: Record<string, PortalSettingOverride>;
  portal_catalog: PortalCatalogItem[];
  cross_portal_dedupe_days: number;
  excluded_companies: string[];
  excluded_title_words: string[];
  search_queries: string[];
  target_locations: string[];
  experience_years: number;
  freshness_value: number;
  freshness_unit: "hours" | "days";
  max_pages_per_query: number;
  daily_cap: number;
  resume_match_filter_enabled: boolean;
  resume_match_threshold: number;
  resume_match_local_only: boolean;
  dry_run: boolean;
  headless: boolean;
  enable_profile_refresh: boolean;
  sidebar_expanded: boolean;
  schedule_enabled: boolean;
  schedule_time: string;
  schedule_live: boolean;
  resume_path: string;
  gemini_model: string;
  ai_fallback_provider: string;
  ai_fallback_model: string;
  ai_fallback_base_url: string;
  ai_fallback_providers: AiFallbackProviderOption[];
  email_summary_enabled: boolean;
  notify_email_to: string;
  /** The Gmail account summaries are sent from. `available` is false when this copy has no Google sign-in set up. */
  gmail: { available: boolean; address: string; name: string };
  /** The connected Gmail is one of the app builders in core/admins.py. */
  is_admin: boolean;
  /** Chose "Continue without signing in" on the first screen. */
  sign_in_skipped: boolean;
  candidate_profile: Record<string, string>;
  secrets_saved: { gemini_api_key: boolean; ai_fallback_api_key: boolean };
  model_options: string[];
}

type Reply = { ok: true; data: unknown } | { ok: false; error: string; fields?: Record<string, string> };
declare global {
  interface Window {
    pywebview?: { api: Record<string, (...args: unknown[]) => Promise<Reply>> };
  }
}

export class ApiError extends Error {
  constructor(
    message: string,
    readonly fields: Record<string, string> = {},
  ) {
    super(message);
  }
}

/** Resolves once Python's functions can be called. */
const ready = new Promise<void>((resolve) => {
  const check = () => window.pywebview?.api?.get_status && resolve();
  check();
  window.addEventListener("pywebviewready", check);
});

async function call<T>(name: string, ...args: unknown[]): Promise<T> {
  await ready;
  const reply = await window.pywebview!.api[name](...args);
  if (!reply.ok) throw new ApiError(reply.error, reply.fields);
  return reply.data as T;
}

export const api = {
  status: () => call<Status>("get_status"),
  data: () => call<Data>("get_data"),
  settings: () => call<Settings>("get_settings"),
  appInfo: () => call<AppInfo>("get_app_info"),
  markVersionSeen: () => call<null>("mark_version_seen"),
  checkForUpdates: () => call<string>("check_for_updates"),
  openUpdate: () => call<null>("open_update"),
  installUpdate: () => call<string>("install_update"),
  log: () => call<string[]>("get_log"),
  startRun: (dryRun: boolean, portals?: string[]) => call<null>("start_run", dryRun, portals ?? null),
  stopRun: () => call<null>("stop_run"),
  openLogin: (portalId = "naukri") => call<null>("open_login", portalId),
  checkLogin: (portalId = "naukri") => call<null>("check_login", portalId),
  setStage: (id: string, stage: Stage, interviewAt: string | null = null) => call<null>("set_stage", id, stage, interviewAt),
  dismissJob: (id: string) => call<null>("dismiss_job", id),
  saveQuestionAnswer: (question: string, answer: string, jobId = "") => call<null>("save_question_answer", question, answer, jobId),
  addApplication: (job: Record<string, string>) => call<string>("add_application", job),
  prepareInterview: (id: string) => call<null>("prepare_interview", id),
  removeApplication: (id: string) => call<null>("remove_application", id),
  openJob: (id: string) => call<null>("open_job", id),
  exportCsv: (ids: string[]) => call<string | null>("export_csv", ids),
  saveSettings: (changes: object) => call<Settings>("save_settings", changes),
  connectGmail: () => call<Settings>("connect_gmail"),
  disconnectGmail: () => call<Settings>("disconnect_gmail"),
  chooseResume: () => call<Settings | null>("choose_resume"),
  autofill: () => call<Settings>("autofill_from_resume"),
  testEmail: () => call<string>("send_test_email"),
};
