import {
  Bookmark, Calendar, CalendarCheck, ChevronRight, CircleCheck, CircleX, FileText, Globe, Hourglass, Layers, List, Play, Plus, Radio,
  Send, Sparkles, Square, TrendingUp, Trophy, UserRound, Zap, type LucideIcon,
} from "lucide-react";
import { Fragment, useEffect, useState, type ReactNode } from "react";
import { api, type Activity, type Kpi, type Settings, type Stage, type Status } from "./api";
import { ActivityChart, ClassicCard as Card, CompanyMark, Dialog, Empty, Field, JobTable, RangePicker, STAGES, Switch, Tag } from "./components";
import { clock, dayAndTime, duration, greeting, plural, shortDate, todayLabel } from "./format";
import { SearchLimits } from "./SearchLimits";
import { useStore } from "./store";

export function Dashboard() {
  const { data, settings } = useStore();
  const name = settings.candidate_profile.full_name?.split(" ")[0];
  return (
    <>
      <div data-rise className="mb-4 flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-3xl leading-tight font-semibold">{greeting()}{name && `, ${name}`}</h1>
          <p className="text-soft">Your job search and application workspace</p>
        </div>
        <p className="flex items-center gap-2 rounded-md border border-line bg-surface px-3 py-1.5 font-medium">
          <Calendar aria-hidden className="size-4 text-brand" />{todayLabel()}
        </p>
      </div>

      <GettingStarted />

      <div className="mb-4 grid gap-4 @lg:grid-cols-2 @4xl:grid-cols-4">
        <KpiCard icon={Send} label="Applications" kpi={data.insights.kpis.applications} percent tone="bg-brand-tint text-brand" />
        <KpiCard icon={CalendarCheck} label="Interviews" kpi={data.insights.kpis.interviews} stage="interview" tone="bg-sky-tint text-sky" />
        <KpiCard icon={Trophy} label="Offers" kpi={data.insights.kpis.offers} stage="offer" tone="bg-marigold-tint text-marigold-ink" />
        <KpiCard icon={CircleX} label="Rejections" kpi={data.insights.kpis.rejections} stage="rejected" percent fewerIsBetter tone="bg-brick-tint text-brick" />
      </div>

      <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_22rem]">
        <div className="@container grid min-w-0 gap-4">
          <div className="grid gap-4 @4xl:grid-cols-[1.08fr_1fr]">
            <ActivityCard />
            <Pipeline />
          </div>
          <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-[1.15fr_1fr_1.1fr]">
            <SetupStatus />
            <LastRun />
            <UpcomingInterviews />
          </div>
          <RecentApplications />
        </div>
        <div className="flex min-w-0 flex-col gap-4">
          <AutomationControl />
          <LiveActivity />
        </div>
      </div>

      <div id="search-limits" className="mt-4"><SearchLimits /></div>
    </>
  );
}

function GettingStarted() {
  const { data, status, settings, go, act } = useStore();
  const enabled = settings.enabled_portals?.length ? settings.enabled_portals : ["naukri"];
  const catalogById = new Map((settings.portal_catalog ?? []).map((p) => [p.id, p]));
  const sessions = status.setup.sessions ?? {};
  const firstLoggedOut = enabled.find((pid) => !(sessions[pid]?.logged_in ?? (pid === "naukri" ? status.setup.session.logged_in : false)));
  const firstLoggedOutName = firstLoggedOut ? (catalogById.get(firstLoggedOut)?.name ?? firstLoggedOut) : "";
  const hasResumeAndProfile = Boolean(status.setup.resume && (settings.candidate_profile.full_name || settings.candidate_profile.skills));
  const hasKeywords = settings.search_queries.length > 0;
  const allLoggedIn = !firstLoggedOut;
  const hasRun = data.runs.length > 0;
  if (hasResumeAndProfile && hasKeywords && allLoggedIn && hasRun) return null;

  const busy = status.state !== "idle";
  const steps = [
    {
      label: "Upload resume & profile",
      done: hasResumeAndProfile,
      onClick: () => go("settings"),
    },
    {
      label: "Pick portals & keywords",
      done: hasKeywords,
      onClick: () => document.getElementById("search-limits")?.scrollIntoView({ behavior: "smooth" }),
    },
    {
      label: firstLoggedOut ? `Log in to ${firstLoggedOutName}` : "Log in to portals",
      done: allLoggedIn,
      onClick: () => { if (!busy && firstLoggedOut) void act(() => api.openLogin(firstLoggedOut)); },
    },
    {
      label: "Run first dry run",
      done: hasRun,
      onClick: () => { if (!busy) void act(() => api.startRun(true)); },
    },
  ];
  const doneCount = steps.filter((s) => s.done).length;
  return (
    <div className="card mb-4 flex flex-wrap items-center gap-2.5 px-4 py-3">
      <span className="mr-1 font-medium">Getting started ({doneCount}/{steps.length})</span>
      {steps.map((step, idx) => (
        <button
          key={step.label}
          type="button"
          onClick={step.onClick}
          className={`inline-flex items-center gap-1.5 rounded-md border px-2.5 py-1 text-sm font-medium transition-colors ${
            step.done
              ? "border-brand/30 bg-brand-tint text-brand-deep"
              : "border-line bg-paper text-ink hover:border-brand"
          }`}
        >
          <span>{step.done ? "✓" : `${idx + 1}.`}</span>
          <span>{step.label}</span>
        </button>
      ))}
    </div>
  );
}

interface KpiProps {
  icon: LucideIcon;
  label: string;
  kpi: Kpi;
  tone: string;
  stage?: Stage;
  percent?: boolean;
  fewerIsBetter?: boolean;
}
function KpiCard({ icon: Icon, label, kpi, tone, stage, percent, fewerIsBetter }: KpiProps) {
  const { showApplications } = useStore();
  const change = kpi.value - kpi.previous;
  const good = fewerIsBetter ? change < 0 : change > 0;
  const size = percent && kpi.previous ? `${Math.round((Math.abs(change) / kpi.previous) * 100)}%` : Math.abs(change);
  return (
    <button type="button" onClick={() => showApplications({ stage: stage ?? "all" })} className="card press group flex items-center gap-4 p-4 text-left hover:border-soft">
      <span className={`grid size-14 shrink-0 place-items-center rounded-lg ${tone}`}><Icon aria-hidden className="size-7" strokeWidth={1.6} /></span>
      <span className="min-w-0 flex-1">
        <span className="block font-medium">{label}</span>
        <span className="flex items-center gap-2">
          <span className="text-3xl leading-none font-semibold">{kpi.value}</span>
          <span className={`text-sm font-medium ${!change ? "text-soft" : good ? "text-brand" : "text-brick"}`} title="Compared with the 30 days before">
            {change ? `${change > 0 ? "+" : "−"}${size}` : "No change"}
          </span>
        </span>
        <span className="mt-1 block text-sm text-soft">Last 30 days</span>
      </span>
      <ChevronRight aria-hidden className="size-5 self-start text-soft group-hover:text-ink" />
    </button>
  );
}

function ActivityCard() {
  const { data } = useStore();
  const [range, setRange] = useState<"7" | "30" | "90">("30");
  return (
    <Card icon={TrendingUp} title="Application activity" note="Applications sent per day" action={<RangePicker value={range} onChange={setRange} />}>
      <ActivityChart days={data.insights.activity[range]} />
    </Card>
  );
}

const PIPELINE: [Stage, LucideIcon][] = [["saved", Bookmark], ["applied", Send], ["under_review", Hourglass], ["interview", Calendar], ["offer", Trophy]];

function Pipeline() {
  const { data, showApplications } = useStore();
  return (
    <Card icon={Layers} title="Application pipeline" note="Track your applications across stages" tour="pipeline">
      <div className="flex flex-1 flex-wrap items-stretch gap-y-2 max-sm:gap-x-2">
        {PIPELINE.map(([stage, Icon], i) => (
          <Fragment key={stage}>
            {i > 0 && <ChevronRight aria-hidden className="size-3.5 shrink-0 self-center text-soft max-sm:hidden" />}
            <button type="button" onClick={() => showApplications({ stage })} className={`press flex min-w-14 flex-1 flex-col items-center justify-center gap-1.5 rounded-lg px-0.5 py-3 hover:outline hover:outline-current ${STAGES[stage].tone}`}>
              <Icon aria-hidden className="size-6" strokeWidth={1.6} />
              <span className="flex min-h-9 items-center text-center text-sm leading-tight font-medium">{STAGES[stage].label}</span>
              <span className="text-2xl leading-none font-semibold">{data.insights.pipeline[stage]}</span>
            </button>
          </Fragment>
        ))}
      </div>
    </Card>
  );
}

function SetupRow({ icon: Icon, name, detail, detailTone, ready, action }: { icon: LucideIcon; name: string; detail: string; detailTone?: string; ready: boolean; action?: ReactNode }) {
  return (
    <li className="flex items-center gap-3 border-b border-line py-2 last:border-0 last:pb-0">
      <Icon aria-hidden className="size-5 shrink-0 text-soft" strokeWidth={1.75} />
      <div className="min-w-0 flex-1">
        <p className="leading-tight font-medium">{name}</p>
        <p className={`truncate text-sm ${detailTone || "text-soft"}`} title={detail}>{detail}</p>
      </div>
      {ready ? <Tag tone="bg-brand-tint text-brand-deep">Ready</Tag> : action}
    </li>
  );
}

function SetupStatus() {
  const { status, settings, go, act, saveSearch } = useStore();
  const [confirmPortal, setConfirmPortal] = useState<{ id: string; name: string } | null>(null);
  const { session, sessions, browser, gemini, resume } = status.setup;
  const busy = status.state !== "idle";
  const small = "btn h-7 px-2.5 text-sm";
  const enabled = settings.enabled_portals?.length ? settings.enabled_portals : ["naukri"];
  const catalogById = new Map((settings.portal_catalog ?? []).map((p) => [p.id, p]));
  const sessionText = (info: { logged_in?: boolean; checked_at?: string }) =>
    status.state === "login" ? "Log in, then close that window"
    : status.state === "checking" ? "Checking your login"
    : info.checked_at ? (info.logged_in ? `Logged in, checked ${dayAndTime(info.checked_at).replace("Today", "today")}` : "Session expired — Log in again")
    : "Log in once to begin";
  const runOne = async (pid: string, dryRun: boolean) => {
    if (saveSearch.current && !(await saveSearch.current())) return;
    await act(() => api.startRun(dryRun, [pid]));
  };
  return (
    <Card icon={CircleCheck} title="Automation status" note="Check readiness or run a single website">
      <ul className="-mt-1">
        {enabled.map((pid) => {
          const info = sessions?.[pid] ?? (pid === "naukri" ? session : {});
          const name = catalogById.get(pid)?.name ?? pid;
          const expired = Boolean(info.checked_at && !info.logged_in && status.state === "idle");
          const isReady = !!info.logged_in && !busy;
          return (
            <SetupRow
              key={pid}
              icon={UserRound}
              name={`${name} session`}
              detail={sessionText(info)}
              detailTone={expired ? "font-medium text-brick" : undefined}
              ready={false}
              action={
                busy ? <Tag tone="bg-mute-tint text-soft">In use</Tag>
                : isReady ? (
                  <div className="flex items-center gap-1.5">
                    <Tag tone="bg-brand-tint text-brand-deep">Ready</Tag>
                    <button
                      type="button"
                      title={settings.dry_run ? `Dry run on ${name} only` : `Live apply on ${name} only`}
                      className={small}
                      onClick={() => (settings.dry_run ? void runOne(pid, true) : setConfirmPortal({ id: pid, name }))}
                    >
                      Run
                    </button>
                  </div>
                )
                : <button className={small} onClick={() => void act(() => api.openLogin(pid))}>{expired ? "Log in again" : "Log in"}</button>
              }
            />
          );
        })}
        <SetupRow icon={Globe} name="Browser" detail={browser ?? "Install Google Chrome or Edge"} ready={!!browser} action={<Tag tone="bg-brick-tint text-brick">Missing</Tag>} />
        <SetupRow icon={Sparkles} name="Gemini AI" detail={gemini ? "API key saved" : "Needed to answer questions"} ready={gemini} action={<button className={small} onClick={() => go("settings")}>Add key</button>} />
        <SetupRow icon={FileText} name="Resume" detail={resume ?? "No file chosen"} ready={!!resume} action={<button className={small} onClick={() => go("settings")}>Choose</button>} />
      </ul>
      {confirmPortal && (
        <Dialog title={`Submit real applications on ${confirmPortal.name}?`} onClose={() => setConfirmPortal(null)}>
          {(close) => <>
            <p>This run will only run on <strong>{confirmPortal.name}</strong> and send real applications up to its daily limit. They cannot be taken back from here.</p>
            <div className="mt-5 flex justify-end gap-2.5">
              <button className="btn" onClick={close}>Cancel</button>
              <button className="btn btn-primary" onClick={() => { const id = confirmPortal.id; close(); void runOne(id, false); }}>Start on {confirmPortal.name}</button>
            </div>
          </>}
        </Dialog>
      )}
    </Card>
  );
}

export const RUN_TONES = { completed: "bg-brand-tint text-brand-deep", stopped: "bg-marigold-tint text-marigold-ink", failed: "bg-brick-tint text-brick" };
export const RUN_LABELS = { completed: "Completed", stopped: "Stopped", failed: "Did not finish" };

/** Splits a run's results into the four figures shown for it. */
export function runFigures(counts: Record<string, number>, dryRun: boolean) {
  const total = Object.values(counts).reduce((sum, n) => sum + n, 0);
  const done = counts[dryRun ? "dry_run" : "applied"] ?? 0;
  const failed = (counts.failed ?? 0) + (counts.blocked ?? 0);
  return { done, failed, skipped: total - done - failed };
}

function LastRun() {
  const { data, settings, go } = useStore();
  const run = data.runs[0];
  if (!run) {
    return (
      <Card icon={Play} title="Last run" note="Most recent automation run">
        <Empty>No runs yet. Start with a dry run: it finds jobs and checks them without applying.</Empty>
      </Card>
    );
  }
  const { done, skipped, failed } = runFigures(run.counts, run.dry_run);
  const catalogById = new Map((settings.portal_catalog ?? []).map((p) => [p.id, p.name]));
  const portalNames = (run.portals ?? []).map((pid) => catalogById.get(pid) ?? pid);
  const figures: [number, string, string][] = [[run.scanned, "Scanned", ""], [done, run.dry_run ? "Ready" : "Applied", ""], [skipped, "Skipped", ""], [failed, "Failed", failed ? "text-brick" : ""]];
  return (
    <Card icon={Play} title="Last run" note="Most recent automation run">
      <div className="mb-1 flex flex-wrap gap-2">
        <Tag tone={RUN_TONES[run.status]}>{RUN_LABELS[run.status]}</Tag>
        {run.dry_run && <Tag tone="bg-mute-tint text-soft">Dry run</Tag>}
        {portalNames.length > 0 && <Tag tone="bg-paper text-soft">{portalNames.join(", ")}</Tag>}
      </div>
      <p className="text-sm text-soft">{dayAndTime(run.started_at)}, took {duration(run.started_at, run.finished_at)}</p>
      <dl className="my-3 grid grid-cols-4 divide-x divide-line">
        {figures.map(([value, label, tone]) => (
          <div key={label} className="flex flex-col-reverse items-center">
            <dt className="text-sm text-soft">{label}</dt>
            <dd className={`text-xl leading-tight font-semibold ${tone}`}>{value}</dd>
          </div>
        ))}
      </dl>
      <button className="btn mt-auto w-full" onClick={() => go("automation")}><List aria-hidden className="size-4" />View run history</button>
    </Card>
  );
}

function UpcomingInterviews() {
  const { data, go } = useStore();
  const now = new Date();
  const upcoming = data.jobs
    .filter((job) => job.interviewAt && new Date(job.interviewAt) >= now)
    .sort((a, b) => a.interviewAt!.localeCompare(b.interviewAt!));
  return (
    <Card icon={Calendar} title="Upcoming interviews" note="Your scheduled interviews" className="md:col-span-2 xl:col-span-1">
      {upcoming.length ? (
        <ul className="-mt-1">
          {upcoming.slice(0, 3).map((job) => (
            <li key={job.id} className="flex items-center gap-3 border-b border-line py-2 last:border-0">
              <CompanyMark name={job.company} />
              <div className="min-w-0 flex-1">
                <p className="truncate leading-tight font-medium">{job.company}</p>
                <p className="truncate text-sm text-soft">{job.title}</p>
              </div>
              <div className="shrink-0 text-right">
                <p className="leading-tight font-medium">{shortDate(job.interviewAt!)}</p>
                <p className="text-sm text-soft">{clock(job.interviewAt!)}</p>
              </div>
            </li>
          ))}
          {upcoming.length > 3 && <li className="pt-1"><button className="link" onClick={() => go("interviews")}>View all {upcoming.length}</button></li>}
        </ul>
      ) : (
        <Empty>Nothing scheduled. When a recruiter calls, open a job's menu and choose Schedule interview.</Empty>
      )}
    </Card>
  );
}

function RecentApplications() {
  const { data, showApplications } = useStore();
  const [adding, setAdding] = useState(false);
  const recent = data.jobs.filter((job) => job.stage && job.stage !== "saved").slice(0, 5);
  return (
    <Card
      icon={List}
      title="Recent applications"
      note="Your latest job applications"
      action={
        <div className="flex items-center gap-4">
          <button className="btn btn-primary" onClick={() => setAdding(true)}><Plus aria-hidden className="size-4" />Add application</button>
          <button className="link" onClick={() => showApplications({})}>View all</button>
        </div>
      }
    >
      {recent.length ? <JobTable jobs={recent} /> : <Empty>Applications appear here as the automation sends them. You can also add ones you sent yourself.</Empty>}
      {adding && <AddApplication onClose={() => setAdding(false)} />}
    </Card>
  );
}

export function AddApplication({ onClose }: { onClose: () => void }) {
  const { act } = useStore();
  const now = new Date();
  const today = new Date(now.getTime() - now.getTimezoneOffset() * 60_000).toISOString().slice(0, 10);
  return (
    <Dialog title="Add application" onClose={onClose}>
      {(close) => <form
        className="space-y-3"
        onSubmit={async (event) => {
          event.preventDefault();
          const job = Object.fromEntries(new FormData(event.currentTarget)) as Record<string, string>;
          if (await act(() => api.addApplication(job), "Application added")) close();
        }}
      >
        <Field label="Job title">{(p) => <input {...p} name="title" required className="field" />}</Field>
        <Field label="Company">{(p) => <input {...p} name="company" required className="field" />}</Field>
        <Field label="Link (optional)">{(p) => <input {...p} name="url" type="url" placeholder="https://" className="field" />}</Field>
        <div className="grid grid-cols-2 gap-3">
          <Field label="Stage">
            {(p) => (
              <select {...p} name="stage" defaultValue="applied" className="field">
                {Object.entries(STAGES).map(([id, { label }]) => <option key={id} value={id}>{label}</option>)}
              </select>
            )}
          </Field>
          <Field label="Date">{(p) => <input {...p} name="day" type="date" required max={today} defaultValue={today} className="field" />}</Field>
        </div>
        <div className="flex justify-end pt-2"><button className="btn btn-primary">Add application</button></div>
      </form>}
    </Dialog>
  );
}

function refreshHint({ ok, last_success }: Status["setup"]["refresh"]) {
  if (ok === false) return "The last refresh failed";
  return last_success ? `Last refreshed ${dayAndTime(last_success)}` : "Re-saves your headline on live runs";
}

const STATES = { idle: "Idle", running: "Running", stopping: "Stopping", login: "Waiting for login", checking: "Checking login" };

export function AutomationControl() {
  const { status, settings, setSettings, act, saveSearch } = useStore();
  const [confirming, setConfirming] = useState(false);
  const idle = status.state === "idle";
  const { used, cap } = status.quota;
  const left = Math.max(0, cap - used);
  const enabled = settings.enabled_portals?.length ? settings.enabled_portals : ["naukri"];
  const catalog = (settings.portal_catalog ?? []).filter((p) => p.implemented);
  const catalogById = new Map(catalog.map((p) => [p.id, p]));
  const sessions = status.setup.sessions ?? {};
  const isLoggedIn = (pid: string) => Boolean(sessions[pid]?.logged_in ?? (pid === "naukri" ? status.setup.session.logged_in : false));
  const loggedInEnabled = enabled.filter(isLoggedIn);
  const hasLoggedOutSelected = enabled.some((pid) => !isLoggedIn(pid)) && loggedInEnabled.length > 0;

  const buildCaps = () => {
    const caps: Record<string, string> = {};
    for (const pid of enabled) {
      const override = settings.portal_settings?.[pid]?.daily_cap;
      const fallback = pid === "naukri" ? settings.daily_cap : (catalogById.get(pid)?.defaultCap ?? settings.daily_cap);
      caps[pid] = String(override ?? fallback);
    }
    return caps;
  };
  const capsKey = JSON.stringify(buildCaps());
  const [portalCaps, setPortalCaps] = useState<Record<string, string>>(() => JSON.parse(capsKey));
  useEffect(() => setPortalCaps(JSON.parse(capsKey)), [capsKey]);

  const change = (changes: Partial<Settings>, done?: string) => void act(async () => setSettings(await api.saveSettings(changes)), done);
  const togglePortal = (pid: string) => {
    const active = enabled.includes(pid);
    if (active && enabled.length <= 1) return;
    const next = active ? enabled.filter((id) => id !== pid) : [...enabled, pid];
    change({ enabled_portals: next });
  };
  const savePortalCap = (pid: string) => {
    const raw = (portalCaps[pid] ?? "").trim();
    const current = JSON.parse(capsKey)[pid];
    if (!raw || raw === current) {
      setPortalCaps(JSON.parse(capsKey));
      return;
    }
    const changes: Record<string, unknown> = { portal_settings: { [pid]: { daily_cap: raw } } };
    if (pid === "naukri") changes.daily_cap = raw;
    void act(
      async () => {
        try {
          setSettings(await api.saveSettings(changes));
        } catch (err) {
          setPortalCaps(JSON.parse(capsKey));
          throw err;
        }
      },
      `${catalogById.get(pid)?.name ?? pid} daily limit saved`,
    );
  };
  const start = async (dryRun: boolean) => {
    // Edits on the Search & limits form count, even if Save was not pressed.
    if (saveSearch.current && !(await saveSearch.current())) return;
    await act(() => api.startRun(dryRun, enabled));
  };
  const selectedNames = enabled.map((pid) => catalogById.get(pid)?.name ?? pid).join(", ");
  const outline = "press inline-flex h-9 items-center justify-center gap-2 rounded-md border border-white/35 font-medium hover:border-white disabled:opacity-45 disabled:hover:border-white/35";

  return (
    <section aria-labelledby="automation-control" data-rise data-tour="automation" className="on-dark rounded-xl bg-brand-deep p-4 text-white">
      <header className="mb-3 flex items-center gap-3">
        <Zap aria-hidden className="size-5 text-marigold" strokeWidth={1.75} />
        <h2 id="automation-control" className="flex-1 text-lg font-semibold">Automation control</h2>
        <span role="status" className="flex items-center gap-2 rounded bg-white/12 px-2 py-0.5 text-sm font-medium">
          <span className={`size-2 rounded-full ${idle ? "bg-white/60" : "animate-pulse bg-marigold"}`} />{STATES[status.state]}
        </span>
      </header>

      <button disabled={!idle} onClick={() => (settings.dry_run ? void start(true) : setConfirming(true))} className="press mb-2.5 flex h-11 w-full items-center justify-center gap-2 rounded-md bg-marigold text-base font-semibold text-ink hover:bg-[#ffc24d] disabled:opacity-50 disabled:hover:bg-marigold">
        <Play aria-hidden className="size-5" />Start automation
      </button>
      <div className="mb-3 grid grid-cols-2 gap-2.5">
        <button disabled={!idle} onClick={() => void start(true)} className={outline}><Layers aria-hidden className="size-4" />Dry run</button>
        <button disabled={status.state !== "running" && status.state !== "login"} onClick={() => void act(api.stopRun)} className={outline}><Square aria-hidden className="size-4" />Stop</button>
      </div>
      {status.message && <p role="alert" className="mb-3 rounded-md bg-white px-3 py-2 text-brick">{status.message}</p>}

      {catalog.length > 1 && (
        <div className="mb-3 border-b border-white/20 pb-3">
          <div className="mb-2 flex items-center justify-between gap-2">
            <span className="text-sm font-medium">Run for websites</span>
            {hasLoggedOutSelected && (
              <button
                type="button"
                disabled={!idle}
                onClick={() => change({ enabled_portals: loggedInEnabled }, "Switched to logged-in websites only")}
                className="text-xs font-medium text-marigold underline underline-offset-2 hover:text-white disabled:opacity-50"
              >
                Logged in only
              </button>
            )}
          </div>
          <div className="flex flex-wrap gap-1.5">
            {catalog.map((portal) => {
              const active = enabled.includes(portal.id);
              const logged = isLoggedIn(portal.id);
              return (
                <button
                  key={portal.id}
                  type="button"
                  disabled={!idle}
                  aria-pressed={active}
                  title={logged ? `${portal.name}: logged in` : `${portal.name}: not logged in yet`}
                  onClick={() => togglePortal(portal.id)}
                  className={`inline-flex h-7 items-center gap-1.5 rounded-md border px-2 text-xs font-medium transition-colors disabled:opacity-50 ${
                    active
                      ? "border-marigold bg-marigold text-ink"
                      : "border-white/25 bg-white/8 text-white/80 hover:border-white/60 hover:text-white"
                  }`}
                >
                  <span aria-hidden className={`size-1.5 rounded-full ${logged ? (active ? "bg-brand-deep" : "bg-marigold") : "bg-current opacity-35"}`} />
                  <span>{portal.name}</span>
                </button>
              );
            })}
          </div>
        </div>
      )}

      <div className="mb-3 flex items-center justify-between gap-3 border-b border-white/20 pb-3">
        <label htmlFor="mode" className="font-medium">Mode</label>
        <select id="mode" disabled={!idle} value={settings.dry_run ? "dry" : "live"} onChange={(e) => change({ dry_run: e.target.value === "dry" })} className="h-9 rounded-md border border-white/35 bg-brand-deep px-2.5 font-medium disabled:opacity-60">
          <option value="live">Live apply</option>
          <option value="dry">Dry run</option>
        </select>
      </div>
      <div className="space-y-3">
        <Switch inverse label="Dry run" hint="Checks jobs without applying" disabled={!idle} checked={settings.dry_run} onChange={(dry_run) => change({ dry_run })} />
        <Switch inverse label="Headless browser" hint="Runs without showing a window" disabled={!idle} checked={settings.headless} onChange={(headless) => change({ headless })} />
        <Switch inverse label="Refresh profile" hint={refreshHint(status.setup.refresh)} disabled={!idle} checked={settings.enable_profile_refresh} onChange={(enable_profile_refresh) => change({ enable_profile_refresh })} />
      </div>

      <div className="mt-3 border-t border-white/20 pt-3">
        <div className="mb-1.5 flex items-baseline justify-between"><span className="font-medium">Daily quota</span><span className="text-lg font-semibold">{used} / {cap}</span></div>
        <div role="progressbar" aria-label="Daily quota used" aria-valuemin={0} aria-valuemax={cap} aria-valuenow={Math.min(used, cap)} className="h-2 rounded-sm bg-white/20">
          <div className="h-2 rounded-sm bg-marigold transition-[width] duration-500 ease-natural" style={{ width: `${cap > 0 ? Math.min(100, (used / cap) * 100) : 0}%` }} />
        </div>
        <div className="mt-2.5 space-y-1.5">
          {enabled.map((pid) => {
            const label = catalogById.get(pid)?.name ?? pid;
            const pUsed = status.portalQuotas?.[pid]?.used ?? (enabled.length === 1 ? used : 0);
            return (
              <div key={pid} className="flex items-center justify-between gap-2 text-xs text-white/90">
                <span className="truncate font-medium">{label} limit</span>
                <div className="flex items-center gap-1.5">
                  <span className="text-white/70">{pUsed} /</span>
                  <input
                    aria-label={`${label} daily apply limit`}
                    inputMode="numeric"
                    disabled={!idle}
                    value={portalCaps[pid] ?? ""}
                    onChange={(e) => setPortalCaps({ ...portalCaps, [pid]: e.target.value })}
                    onBlur={() => savePortalCap(pid)}
                    onKeyDown={(e) => { if (e.key === "Enter") (e.target as HTMLInputElement).blur(); }}
                    className="h-6 w-12 rounded border border-white/30 bg-white/10 px-1.5 text-center font-medium text-white focus:border-marigold focus:outline-none disabled:opacity-50"
                  />
                </div>
              </div>
            );
          })}
        </div>
      </div>

      {confirming && (
        <Dialog title="Submit real applications?" onClose={() => setConfirming(false)}>
          {(close) => <>
          <p>This run can send up to {plural(left, "application")} on <strong>{selectedNames}</strong> today. They cannot be taken back from here.</p>
          <div className="mt-5 flex justify-end gap-2.5">
            <button className="btn" onClick={close}>Cancel</button>
            <button className="btn btn-primary" onClick={() => { close(); void start(false); }}>Start applying</button>
          </div>
          </>}
        </Dialog>
      )}
    </section>
  );
}

const DOTS: Record<Activity["kind"], string> = { info: "bg-sky", success: "bg-brand", skip: "bg-marigold", error: "bg-brick" };

function LiveActivity() {
  const { status, go } = useStore();
  const latest = status.activity.slice(-30).reverse();
  return (
    <Card icon={Radio} title="Live activity" className="min-h-64 flex-1 basis-0 overflow-hidden" action={<button className="link" onClick={() => go("automation")}>View full log</button>}>
      {latest.length ? (
        <ol tabIndex={0} aria-label="Latest events, newest first" className="min-h-0 flex-1 overflow-y-auto">
          {latest.map((event) => (
            <li key={event.id} className="rise-in flex gap-3 border-b border-line py-2 last:border-0">
              <span aria-hidden className={`mt-1.5 size-2.5 shrink-0 rounded-full ${DOTS[event.kind]}`} />
              <time className="shrink-0 text-sm leading-[1.6] text-soft">{clock(event.time)}</time>
              <span className="min-w-0 break-words">{event.text}</span>
            </li>
          ))}
        </ol>
      ) : (
        <Empty>Each job the automation finds, checks or applies to shows here while it runs.</Empty>
      )}
    </Card>
  );
}
