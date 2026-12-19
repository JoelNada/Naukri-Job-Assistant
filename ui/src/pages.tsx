import { Bookmark, Download, ExternalLink, Plus, Sparkles } from "lucide-react";
import { useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { api, type Job, type Settings } from "./api";
import { ActivityChart, Bars, Card, Dialog, Empty, Field, JobMenu, JobTable, RangePicker, STAGES, STAGE_IDS, StageTag, Switch, Tag } from "./components";
import { AddApplication, AutomationControl, RUN_LABELS, RUN_TONES, runFigures } from "./Dashboard";
import { clock, dayAndTime, duration, longDate, plural } from "./format";
import { useStore } from "./store";

const PAGE_SIZE = 50;

export function PageHead({ title, note, children }: { title: string; note: string; children?: ReactNode }) {
  return (
    <div data-rise className="mb-4 flex flex-wrap items-end justify-between gap-3">
      <div>
        <h1 className="text-4xl leading-tight font-semibold tracking-[-0.02em]">{title}</h1>
        <p className="text-soft">{note}</p>
      </div>
      {children && <div className="flex max-w-full flex-wrap items-center gap-2.5">{children}</div>}
    </div>
  );
}

const matches = (job: Job, search: string) => `${job.title} ${job.company}`.toLowerCase().includes(search.trim().toLowerCase());

/** Shows a long list a page at a time. Give it a `key` that changes with the filters to start over. */
function PagedJobs({ jobs, dateLabel }: { jobs: Job[]; dateLabel?: string }) {
  const [shown, setShown] = useState(PAGE_SIZE);
  return (
    <>
      <JobTable jobs={jobs.slice(0, shown)} dateLabel={dateLabel} />
      {jobs.length > shown && (
        <button className="btn mt-3 self-center" onClick={() => setShown(shown + PAGE_SIZE)}>Show more ({jobs.length - shown} left)</button>
      )}
    </>
  );
}

export function Applications() {
  const { data, filter, act } = useStore();
  const [search, setSearch] = useState(filter.search);
  const [stage, setStage] = useState<string>(filter.stage);
  const [portal, setPortal] = useState("all");
  const [day, setDay] = useState("");
  const [adding, setAdding] = useState(false);
  useEffect(() => {
    setSearch(filter.search);
    setStage(filter.stage);
    setPortal("all");
    setDay("");
  }, [filter]);

  // Jobs the user never applied to can be listed too, so every result can be found and exported.
  const outcomes = useMemo(() => [...new Map(data.jobs.filter((j) => !j.stage).map((j) => [j.status, j.statusLabel]))], [data.jobs]);
  const portals = useMemo(() => [...new Map(data.jobs.map((j) => [j.platform, j.platformLabel || j.platform]))], [data.jobs]);
  const jobs = data.jobs.filter((job) => {
    if (!matches(job, search)) return false;
    if (portal !== "all" && job.platform !== portal) return false;
    if (day && (job.appliedOn ?? job.seenOn).slice(0, 10) !== day) return false;
    if (stage === "everything") return true;
    if (stage === "all") return (job.stage && job.stage !== "saved") || (!job.stage && job.status === "unconfirmed");
    if (stage.startsWith("status:")) return !job.stage && job.status === stage.slice(7);
    return job.stage === stage;
  });
  return (
    <>
      <PageHead title="Applications" note="Everything you have applied to, and where each one stands">
        <button className="btn" disabled={!jobs.length} onClick={() => void act(() => api.exportCsv(jobs.map((j) => j.id)), (text) => text)}>
          <Download aria-hidden className="size-4" />Export CSV
        </button>
        <button className="btn btn-primary" onClick={() => setAdding(true)}><Plus aria-hidden className="size-4" />Add application</button>
      </PageHead>
      <Card
        title={plural(jobs.length, "job")}
        note={day ? `On ${longDate(day)}` : undefined}
        action={
          <div className="flex max-w-full flex-wrap items-center gap-2.5">
            {day && <button type="button" className="link" onClick={() => setDay("")}>All days</button>}
            <input aria-label="Day applied" title="Show one day" type="date" max={new Date().toLocaleDateString("en-CA")} value={day} onChange={(e) => setDay(e.target.value)} className="field w-40" />
            <input aria-label="Search by title or company" type="search" placeholder="Search title or company" value={search} onChange={(e) => setSearch(e.target.value)} className="field w-60" />
            {portals.length > 1 && (
              <select aria-label="Job portal" value={portal} onChange={(e) => setPortal(e.target.value)} className="field w-40">
                <option value="all">All portals</option>
                {portals.map(([id, label]) => <option key={id} value={id}>{label}</option>)}
              </select>
            )}
            <select aria-label="Stage or result" value={stage} onChange={(e) => setStage(e.target.value)} className="field w-52">
              <option value="all">All applications</option>
              <option value="everything">Every job found</option>
              <optgroup label="Stage">{STAGE_IDS.map((id) => <option key={id} value={id}>{STAGES[id].label}</option>)}</optgroup>
              {outcomes.length > 0 && <optgroup label="Not applied">{outcomes.map(([status, label]) => <option key={status} value={`status:${status}`}>{label}</option>)}</optgroup>}
            </select>
          </div>
        }
      >
        {jobs.length
          ? <PagedJobs key={`${search}|${portal}|${stage}|${day}`} jobs={jobs} />
          : <Empty>No jobs match. Change the day, search or stage, or add an application you sent yourself.</Empty>}
      </Card>
      {adding && <AddApplication onClose={() => setAdding(false)} />}
    </>
  );
}

export function Discover() {
  const { data, act, go } = useStore();
  const [search, setSearch] = useState("");
  const open = data.jobs.filter((job) => !job.dismissed && (!job.stage || job.stage === "saved") && job.status !== "unconfirmed" && matches(job, search));
  const unknownQ = open.filter((job) => job.status === "skipped_unknown_question");
  const blocked = open.filter((job) => job.status === "blocked");
  const limited = open.filter((job) => job.status === "ai_limit");
  const external = open.filter((job) => job.status === "skipped_external");
  const handled = new Set(["skipped_unknown_question", "blocked", "ai_limit", "skipped_external"]);
  const others = open.filter((job) => !handled.has(job.status));
  return (
    <>
      <PageHead title="Action required" note="Jobs the automation could not finish, and why. Answer once or apply yourself.">
        <input aria-label="Search these jobs" type="search" placeholder="Search title or company" value={search} onChange={(e) => setSearch(e.target.value)} className="field w-64" />
      </PageHead>
      <div className="grid gap-4">
        {unknownQ.length > 0 && (
          <Card title={`${plural(unknownQ.length, "job")} skipped on an unknown question`} note="Type the answer once to save it for future runs, or apply yourself." className="border-brand/40 bg-brand-tint/35">
            <UnknownQuestionJobs key={search} jobs={unknownQ} act={act} />
          </Card>
        )}
        {blocked.length > 0 && (
          <Card title={`${plural(blocked.length, "job")} needed verification on the portal`} note="The portal asked for a human check (such as Cloudflare/CAPTCHA). Open it in your browser, then click I applied." className="border-marigold bg-marigold-tint/60">
            <ManualJobs key={search} jobs={blocked} act={act} openLabel={(job) => `Apply on ${job.platformLabel || "portal"}`} showReason />
          </Card>
        )}
        {limited.length > 0 && (
          <Card title={`${plural(limited.length, "job")} stopped at your Gemini API limit`} note="The automation needed AI for these and your key ran out of requests. Apply yourself, or leave them: the next run tries again." className="border-marigold bg-marigold-tint">
            <ManualJobs key={search} jobs={limited} act={act} openLabel={(job) => `Apply on ${job.platformLabel || "portal"}`} showReason />
          </Card>
        )}
        <Card title="Apply on the company's site" note="These need you: they do not accept direct applications through the portal" tour="external">
          {external.length ? <ManualJobs key={search} jobs={external} act={act} openLabel="Open" /> : <Empty>Company-site jobs collect here after a run, so you can apply to them yourself.</Empty>}
        </Card>
        <Card title="Other jobs found" note="Checked in a dry run, skipped, or not completed. Open a row's menu to see why.">
          {others.length
            ? <PagedJobs key={search} jobs={others} dateLabel="Found on" />
            : <Empty action={<button className="btn" onClick={() => go("dashboard")}>Go to dashboard</button>}>Nothing here. Start a dry run from the dashboard to see what is out there.</Empty>}
        </Card>
      </div>
    </>
  );
}

const extractQuestion = (reason: string) => reason.replace(/^(?:\[\d+%\s*Match\]\s*)?Unknown question:\s*/i, "").trim();

function UnknownQuestionJobs({ jobs, act }: { jobs: Job[]; act: ReturnType<typeof useStore>["act"] }) {
  const [answers, setAnswers] = useState<Record<string, string>>({});
  const [shown, setShown] = useState(10);
  return (
    <>
      <ul>
        {jobs.slice(0, shown).map((job) => {
          const question = extractQuestion(job.reason || "");
          const value = answers[job.id] ?? "";
          return (
            <li key={job.id} className="space-y-2 border-b border-line/70 py-3 last:border-0">
              <div className="flex flex-wrap items-center gap-2.5">
                <div className="min-w-0 flex-1 basis-44">
                  <p className="truncate font-medium">{job.title}</p>
                  <p className="truncate text-sm text-soft">
                    {job.company}, found {longDate(job.seenOn)}
                    {job.platformLabel ? ` · ${job.platformLabel}` : ""}
                  </p>
                  {question && <p className="mt-0.5 text-sm font-medium text-ink">Question: {question}</p>}
                </div>
                <button className="btn" disabled={!job.hasLink} onClick={() => void act(() => api.openJob(job.id))}><ExternalLink aria-hidden className="size-4" />Apply on {job.platformLabel || "portal"}</button>
                <button className="btn" onClick={() => void act(() => api.setStage(job.id, "applied"), "Marked as applied")}>I applied</button>
                <button className="btn" onClick={() => void act(() => api.dismissJob(job.id), "Dismissed")}>Dismiss</button>
              </div>
              {question && (
                <form
                  className="flex flex-wrap items-center gap-2"
                  onSubmit={(e) => {
                    e.preventDefault();
                    if (!value.trim()) return;
                    void act(() => api.saveQuestionAnswer(question, value.trim(), job.id), "Answer saved for future runs");
                  }}
                >
                  <input
                    aria-label={`Answer for ${question}`}
                    placeholder="Type your answer to remember for future runs..."
                    value={value}
                    onChange={(e) => setAnswers({ ...answers, [job.id]: e.target.value })}
                    className="field min-w-52 flex-1"
                  />
                  <button className="btn btn-primary" disabled={!value.trim()}>Save answer</button>
                </form>
              )}
            </li>
          );
        })}
      </ul>
      {jobs.length > shown && (
        <button type="button" className="btn mt-3" onClick={() => setShown(shown + 20)}>
          Show more ({jobs.length - shown} left)
        </button>
      )}
    </>
  );
}

function ManualJobs({ jobs, act, openLabel, showReason }: { jobs: Job[]; act: ReturnType<typeof useStore>["act"]; openLabel: string | ((job: Job) => string); showReason?: boolean }) {
  const [shown, setShown] = useState(8);
  const showPortal = new Set(jobs.map((j) => j.platform)).size > 1;
  return (
    <>
      <ul>
        {jobs.slice(0, shown).map((job) => (
          <li key={job.id} className="flex flex-wrap items-center gap-2.5 border-b border-line/70 py-3 last:border-0">
            <div className="min-w-0 flex-1 basis-44">
              <p className="truncate font-medium">{job.title}</p>
              <p className="truncate text-sm text-soft">
                {job.company}, found {longDate(job.seenOn)}
                {showPortal && job.platformLabel ? ` · ${job.platformLabel}` : ""}
              </p>
              {showReason && job.reason && <p className="mt-0.5 text-sm break-words text-marigold-ink">{job.reason.replace(/\. Apply yourself from Action required\.$/, ".")}</p>}
            </div>
            {job.stage === "saved"
              ? <StageTag job={job} />
              : <button className="btn" onClick={() => void act(() => api.setStage(job.id, "saved"), "Saved")}><Bookmark aria-hidden className="size-4" />Save</button>}
            <button className="btn" disabled={!job.hasLink} onClick={() => void act(() => api.openJob(job.id))}><ExternalLink aria-hidden className="size-4" />{typeof openLabel === "function" ? openLabel(job) : openLabel}</button>
            <button className="btn" onClick={() => void act(() => api.setStage(job.id, "applied"), "Marked as applied")}>I applied</button>
            <button className="btn" onClick={() => void act(() => api.dismissJob(job.id), "Dismissed")}>Dismiss</button>
          </li>
        ))}
      </ul>
      {jobs.length > shown && <button className="btn mt-3 self-center" onClick={() => setShown(shown + PAGE_SIZE)}>Show more ({jobs.length - shown} left)</button>}
    </>
  );
}

/** Starts a run every day, even while the app is closed. */
function DailyRun() {
  const { settings, setSettings, act } = useStore();
  const [confirming, setConfirming] = useState(false);
  const [time, setTime] = useState(settings.schedule_time);
  useEffect(() => setTime(settings.schedule_time), [settings.schedule_time]);
  const change = (changes: Partial<Settings>, done: string) => act(async () => setSettings(await api.saveSettings(changes)), done);
  const saveTime = async () => {
    if (time !== settings.schedule_time && !(await change({ schedule_time: time }, "Daily run updated"))) setTime(settings.schedule_time);
  };
  return (
    <Card title="Daily run" note="Runs once a day, even when this app is closed" tour="daily">
      <div className="space-y-3">
        <Switch
          label="Run every day"
          hint="Your computer must be on and signed in"
          checked={settings.schedule_enabled}
          onChange={(schedule_enabled) => void change({ schedule_enabled }, schedule_enabled ? `The app will run every day at ${settings.schedule_time}` : "Daily run turned off")}
        />
        <div className="grid grid-cols-2 gap-3">
          <Field label="Time">{(p) => <input {...p} type="time" required value={time} onChange={(e) => setTime(e.target.value)} onBlur={() => void saveTime()} className="field" />}</Field>
          <Field label="What it does">
            {(p) => (
              <select {...p} value={settings.schedule_live ? "live" : "dry"} onChange={(e) => (e.target.value === "live" ? setConfirming(true) : void change({ schedule_live: false }, "The daily run will only check jobs"))} className="field">
                <option value="dry">Dry run</option>
                <option value="live">Live apply</option>
              </select>
            )}
          </Field>
        </div>
      </div>
      {confirming && (
        <Dialog title="Apply every day without asking?" onClose={() => setConfirming(false)}>
          {(close) => <>
            <p>The daily run will send real applications across your enabled portals without asking you first. They cannot be taken back from here.</p>
            <div className="mt-5 flex justify-end gap-2.5">
              <button className="btn" onClick={close}>Cancel</button>
              <button className="btn btn-primary" onClick={() => { close(); void change({ schedule_live: true }, "The daily run will send real applications"); }}>Allow live applying</button>
            </div>
          </>}
        </Dialog>
      )}
    </Card>
  );
}

export function Automation() {
  const { data, status } = useStore();
  const [log, setLog] = useState<string[]>([]);
  const [search, setSearch] = useState("");
  const box = useRef<HTMLPreElement>(null);
  const atBottom = useRef(true);
  useEffect(() => {
    let current = true;
    api.log().then((lines) => current && setLog(lines), () => undefined);
    return () => void (current = false);
  }, [status]);
  const text = (search ? log.filter((line) => line.toLowerCase().includes(search.toLowerCase())) : log).join("\n");
  // Follow new lines only while the reader is already at the bottom.
  useEffect(() => {
    if (atBottom.current && box.current) box.current.scrollTop = box.current.scrollHeight;
  }, [text]);

  return (
    <>
      <PageHead title="Automation" note="Start a run, look back at earlier ones, and read the full log" />
      <div className="grid gap-4 lg:grid-cols-[22rem_minmax(0,1fr)]">
        <div className="space-y-4"><AutomationControl /><DailyRun /></div>
        <Card title="Run history" className="max-h-[30rem]" tour="history">
          {data.runs.length ? (
            <div role="region" tabIndex={0} aria-label="Past runs" className="relative min-h-0 overflow-auto overscroll-contain">
              <table className="w-full text-left">
                <thead className="sticky top-0 bg-paper text-soft">
                  <tr>{["Started", "Took", "Result", "Scanned", "Applied", "Skipped", "Failed"].map((h) => <th key={h} scope="col" className="px-3 py-2 font-medium">{h}</th>)}</tr>
                </thead>
                <tbody>
                  {data.runs.map((run) => {
                    const { done, skipped, failed } = runFigures(run.counts, run.dry_run);
                    return (
                      <tr key={run.started_at} className="border-b border-line last:border-0">
                        <td className="px-3 py-2 whitespace-nowrap">{dayAndTime(run.started_at)}</td>
                        <td className="px-3 py-2 whitespace-nowrap">{duration(run.started_at, run.finished_at)}</td>
                        <td className="px-3 py-2"><Tag tone={RUN_TONES[run.status]}>{RUN_LABELS[run.status]}</Tag></td>
                        <td className="px-3 py-2">{run.scanned}</td>
                        <td className="px-3 py-2 whitespace-nowrap">{run.dry_run ? `Dry run, ${done} ready` : done}</td>
                        <td className="px-3 py-2">{skipped}</td>
                        <td className="px-3 py-2">{failed}</td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          ) : <Empty>Runs are listed here once you have started one.</Empty>}
        </Card>
        <Card
          title="Full log"
          note="Since the app was opened. Older logs are kept on your computer for 30 days."
          className="lg:col-span-2"
          action={<input aria-label="Filter the log" type="search" placeholder="Filter the log" value={search} onChange={(e) => setSearch(e.target.value)} className="field w-56" />}
        >
          <pre
            ref={box}
            role="region"
            tabIndex={0}
            aria-label="Log"
            onScroll={(e) => {
              const el = e.currentTarget;
              atBottom.current = el.scrollHeight - el.scrollTop - el.clientHeight < 40;
            }}
            className="h-80 overflow-auto rounded-md bg-paper p-3 font-sans text-sm leading-relaxed break-words whitespace-pre-wrap"
          >
            {text || (search ? "No lines match." : "Nothing logged yet.")}
          </pre>
        </Card>
      </div>
    </>
  );
}

export function Interviews() {
  const { data } = useStore();
  const now = Date.now();
  const time = (job: Job) => new Date(job.interviewAt!).getTime();
  const jobs = data.jobs.filter((job) => job.stage === "interview");
  const dated = jobs.filter((job) => job.interviewAt);
  const groups: [string, Job[], string][] = [
    ["Coming up", dated.filter((j) => time(j) >= now).sort((a, b) => time(a) - time(b)), "No interviews ahead. Open a job's menu and choose Schedule interview to add one."],
    ["Needs a date", jobs.filter((j) => !j.interviewAt), ""],
    ["Past, waiting for a result", dated.filter((j) => time(j) < now).sort((a, b) => time(b) - time(a)), ""],
  ];
  return (
    <>
      <PageHead title="Interviews" note="Dates you have agreed, with AI preparation made from the job and your resume" />
      <div className="grid gap-4">
        {groups.filter(([, list, empty]) => list.length || empty).map(([title, list, empty]) => (
          <Card key={title} title={title}>
            {list.length ? (
              <ul>
                {list.map((job) => (
                  <li key={job.id} className="border-b border-line py-2.5 last:border-0">
                    <div className="flex items-center gap-4">
                      <div className="w-36 shrink-0">
                        {job.interviewAt
                          ? <><p className="font-medium">{longDate(job.interviewAt)}</p><p className="text-sm text-soft">{clock(job.interviewAt)}</p></>
                          : <p className="text-soft">No date yet</p>}
                      </div>
                      <div className="min-w-0 flex-1">
                        <p className="truncate font-medium">{job.company}</p>
                        <p className="truncate text-sm text-soft">{job.title}</p>
                      </div>
                      <JobMenu job={job} />
                    </div>
                    <InterviewPrep job={job} />
                  </li>
                ))}
              </ul>
            ) : <Empty>{empty}</Empty>}
          </Card>
        ))}
      </div>
    </>
  );
}

function InterviewPrep({ job }: { job: Job }) {
  const { status, act } = useStore();
  const busy = status.preparing.includes(job.id);
  const prep = job.prep;
  const ready = prep && !prep.error && prep.questions?.length;
  const make = (
    <button className="btn" disabled={busy || !status.setup.gemini} title={status.setup.gemini ? undefined : "Add your Gemini API key under Settings first"} onClick={() => void act(() => api.prepareInterview(job.id), "Preparing your interview kit")}>
      <Sparkles aria-hidden className="size-4" />{busy ? "Preparing…" : ready ? "Make it again" : "Prepare with AI"}
    </button>
  );
  if (!ready) {
    return (
      <div role="status" className="mt-2 flex flex-wrap items-center gap-3 sm:pl-40">
        {make}
        <p className="text-sm text-soft">{busy ? "Reading the job and your resume. This takes a few seconds." : prep?.error ?? (status.setup.gemini ? "Likely questions and points to make, from this job and your resume." : "Add your Gemini API key under Settings to prepare.")}</p>
      </div>
    );
  }
  return (
    <details className="mt-2 rounded-md bg-paper p-3 sm:ml-40">
      <summary className="font-medium">Interview kit: {plural(prep.questions!.length, "likely question")}</summary>
      <div className="mt-3 grid gap-4">
        {prep.summary && <p>{prep.summary}</p>}
        {!prep.from_description && <p className="text-sm text-marigold-ink">No job description was saved for this job, so this is based on the title only.</p>}
        <ol className="grid list-decimal gap-3 pl-5">
          {prep.questions!.map((q) => (
            <li key={q.question}>
              <p className="font-medium">{q.question}</p>
              {q.why && <p className="text-sm text-soft">{q.why}</p>}
              {q.points.length > 0 && <ul className="mt-1 list-disc pl-5">{q.points.map((point) => <li key={point}>{point}</li>)}</ul>}
            </li>
          ))}
        </ol>
        {!!prep.revise?.length && <div><p className="font-medium">Revise before the interview</p><p>{prep.revise.join(", ")}</p></div>}
        {!!prep.ask?.length && <div><p className="font-medium">Questions you can ask them</p><ul className="list-disc pl-5">{prep.ask.map((a) => <li key={a}>{a}</li>)}</ul></div>}
        <div className="flex flex-wrap items-center gap-3">{make}<span className="text-sm text-soft">Made {dayAndTime(prep.made_at)}</span></div>
      </div>
    </details>
  );
}

export function Analytics() {
  const { data } = useStore();
  const [range, setRange] = useState<"7" | "30" | "90">("90");
  const { activity, outcomes, keywords, pipeline, portals } = data.insights;
  const sent = activity[range].reduce((sum, d) => sum + d.count, 0);
  return (
    <>
      <PageHead title="Analytics" note="What your job search has produced so far" />
      <div className="grid gap-4 lg:grid-cols-3">
        <Card title={`${plural(sent, "application")} sent`} note={`In the last ${range} days`} className="lg:col-span-3" action={<RangePicker value={range} onChange={setRange} />}>
          <ActivityChart days={activity[range]} height={240} />
        </Card>
        <Card title="Jobs by stage" note="Where they stand now">
          <Bars items={STAGE_IDS.filter((s) => pipeline[s]).map((s) => ({ label: STAGES[s].label, count: pipeline[s] }))} empty="Stages fill in as you apply and hear back." />
        </Card>
        <Card title="What happened to jobs found" note="Last 30 days">
          <Bars items={outcomes} empty="Results appear after your first run." />
        </Card>
        <Card title="Keywords that led to applications" note="Last 30 days">
          <Bars items={keywords} empty="Shows which keywords work best once you have applied." />
        </Card>
        {portals && portals.length > 1 && (
          <Card title="Applications by portal" note="Across all recorded applications" className="lg:col-span-3">
            <Bars items={portals} empty="Applications will be broken down by portal." />
          </Card>
        )}
      </div>
    </>
  );
}
