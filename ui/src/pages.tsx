import { Bookmark, CalendarDays, Download, ExternalLink, History, ListFilter, Plus, ScrollText, SearchCheck, Tags, TrendingUp } from "lucide-react";
import { useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { api, type Job } from "./api";
import { ActivityChart, Bars, Card, Empty, JobMenu, JobTable, RangePicker, STAGES, STAGE_IDS, StageTag, Tag } from "./components";
import { AddApplication, AutomationControl, RUN_LABELS, RUN_TONES, runFigures } from "./Dashboard";
import { clock, dayAndTime, duration, longDate, plural } from "./format";
import { useStore } from "./store";

const PAGE_SIZE = 50;

export function PageHead({ title, note, children }: { title: string; note: string; children?: ReactNode }) {
  return (
    <div data-rise className="mb-4 flex flex-wrap items-end justify-between gap-3">
      <div>
        <h1 className="text-3xl leading-tight font-semibold">{title}</h1>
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
  const [day, setDay] = useState("");
  const [adding, setAdding] = useState(false);
  useEffect(() => {
    setSearch(filter.search);
    setStage(filter.stage);
    setDay("");
  }, [filter]);

  // Jobs the user never applied to can be listed too, so every result can be found and exported.
  const outcomes = useMemo(() => [...new Map(data.jobs.filter((j) => !j.stage).map((j) => [j.status, j.statusLabel]))], [data.jobs]);
  const jobs = data.jobs.filter((job) => {
    if (!matches(job, search)) return false;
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
        icon={ListFilter}
        title={plural(jobs.length, "job")}
        note={day ? `On ${longDate(day)}` : undefined}
        action={
          <div className="flex max-w-full flex-wrap items-center gap-2.5">
            {day && <button type="button" className="link" onClick={() => setDay("")}>All days</button>}
            <input aria-label="Day applied" title="Show one day" type="date" max={new Date().toLocaleDateString("en-CA")} value={day} onChange={(e) => setDay(e.target.value)} className="field w-40" />
            <input aria-label="Search by title or company" type="search" placeholder="Search title or company" value={search} onChange={(e) => setSearch(e.target.value)} className="field w-60" />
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
          ? <PagedJobs key={`${search}|${stage}|${day}`} jobs={jobs} />
          : <Empty>No jobs match. Change the day, search or stage, or add an application you sent yourself.</Empty>}
      </Card>
      {adding && <AddApplication onClose={() => setAdding(false)} />}
    </>
  );
}

export function Discover() {
  const { data, act, go } = useStore();
  const [search, setSearch] = useState("");
  const open = data.jobs.filter((job) => (!job.stage || job.stage === "saved") && job.status !== "unconfirmed" && matches(job, search));
  const external = open.filter((job) => job.status === "skipped_external");
  const others = open.filter((job) => job.status !== "skipped_external");
  return (
    <>
      <PageHead title="Discover jobs" note="Jobs the automation found but has not applied to">
        <input aria-label="Search found jobs" type="search" placeholder="Search title or company" value={search} onChange={(e) => setSearch(e.target.value)} className="field w-64" />
      </PageHead>
      <div className="grid gap-4">
        <Card icon={ExternalLink} title="Apply on the company's site" note="These need you: they do not accept applications through Naukri" tour="external">
          {external.length ? <ExternalJobs key={search} jobs={external} act={act} /> : <Empty>Company-site jobs collect here after a run, so you can apply to them yourself.</Empty>}
        </Card>
        <Card icon={SearchCheck} title="Other jobs found" note="Checked in a dry run, skipped, or not completed">
          {others.length
            ? <PagedJobs key={search} jobs={others} dateLabel="Found on" />
            : <Empty action={<button className="btn" onClick={() => go("dashboard")}>Go to dashboard</button>}>Nothing here. Start a dry run from the dashboard to see what is out there.</Empty>}
        </Card>
      </div>
    </>
  );
}

function ExternalJobs({ jobs, act }: { jobs: Job[]; act: ReturnType<typeof useStore>["act"] }) {
  const [shown, setShown] = useState(8);
  return (
    <>
      <ul>
        {jobs.slice(0, shown).map((job) => (
          <li key={job.id} className="flex flex-wrap items-center gap-2.5 border-b border-line py-2 last:border-0">
            <div className="min-w-0 flex-1 basis-44">
              <p className="truncate font-medium">{job.title}</p>
              <p className="truncate text-sm text-soft">{job.company}, found {longDate(job.seenOn)}</p>
            </div>
            {job.stage === "saved"
              ? <StageTag job={job} />
              : <button className="btn" onClick={() => void act(() => api.setStage(job.id, "saved"), "Saved")}><Bookmark aria-hidden className="size-4" />Save</button>}
            <button className="btn" disabled={!job.hasLink} onClick={() => void act(() => api.openJob(job.id))}>Open</button>
            <button className="btn" onClick={() => void act(() => api.setStage(job.id, "applied"), "Marked as applied")}>I applied</button>
          </li>
        ))}
      </ul>
      {jobs.length > shown && <button className="btn mt-3 self-center" onClick={() => setShown(shown + PAGE_SIZE)}>Show more ({jobs.length - shown} left)</button>}
    </>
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
        <div><AutomationControl /></div>
        <Card icon={History} title="Run history" className="max-h-[30rem]" tour="history">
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
          icon={ScrollText}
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
      <PageHead title="Interviews" note="Dates you have agreed, and interviews waiting for a result" />
      <div className="grid gap-4">
        {groups.filter(([, list, empty]) => list.length || empty).map(([title, list, empty]) => (
          <Card key={title} icon={CalendarDays} title={title}>
            {list.length ? (
              <ul>
                {list.map((job) => (
                  <li key={job.id} className="flex items-center gap-4 border-b border-line py-2.5 last:border-0">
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

export function Analytics() {
  const { data } = useStore();
  const [range, setRange] = useState<"7" | "30" | "90">("90");
  const { activity, outcomes, keywords, pipeline } = data.insights;
  const sent = activity[range].reduce((sum, d) => sum + d.count, 0);
  return (
    <>
      <PageHead title="Analytics" note="What your job search has produced so far" />
      <div className="grid gap-4 lg:grid-cols-3">
        <Card icon={TrendingUp} title={`${plural(sent, "application")} sent`} note={`In the last ${range} days`} className="lg:col-span-3" action={<RangePicker value={range} onChange={setRange} />}>
          <ActivityChart days={activity[range]} height={240} />
        </Card>
        <Card icon={ListFilter} title="Jobs by stage" note="Where they stand now">
          <Bars items={STAGE_IDS.filter((s) => pipeline[s]).map((s) => ({ label: STAGES[s].label, count: pipeline[s] }))} empty="Stages fill in as you apply and hear back." />
        </Card>
        <Card icon={SearchCheck} title="What happened to jobs found" note="Last 30 days">
          <Bars items={outcomes} empty="Results appear after your first run." />
        </Card>
        <Card icon={Tags} title="Keywords that led to applications" note="Last 30 days">
          <Bars items={keywords} empty="Shows which keywords work best once you have applied." />
        </Card>
      </div>
    </>
  );
}
