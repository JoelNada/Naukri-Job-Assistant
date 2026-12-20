import { EllipsisVertical, Search, X, type LucideIcon } from "lucide-react";
import { useEffect, useId, useRef, useState, type ReactNode } from "react";
import { api, type DayCount, type Job, type Stage } from "./api";
import { longDate, plural, shortDate } from "./format";
import { Status, StatusIndicator, StatusLabel, type StatusVariant } from "@/components/ui/status";
import { useCountUp } from "./motion";
import { useStore } from "./store";

export const STAGES: Record<Stage, { label: string; tone: string; variant: StatusVariant }> = {
  saved: { label: "Saved", tone: "bg-mute-tint text-ink", variant: "default" },
  applied: { label: "Applied", tone: "bg-brand-tint text-brand-deep", variant: "success" },
  under_review: { label: "Under review", tone: "bg-marigold-tint text-marigold-ink", variant: "warning" },
  interview: { label: "Interview", tone: "bg-sky-tint text-sky", variant: "info" },
  offer: { label: "Offer", tone: "bg-brand text-white", variant: "strong" },
  rejected: { label: "Rejected", tone: "bg-brick-tint text-brick", variant: "error" },
};

/** What each automation result looks like before the user moves the job to a stage. */
const RESULTS: Record<string, StatusVariant> = {
  applied: "success",
  manual: "success",
  unconfirmed: "warning",
  ai_limit: "warning",
  skipped_unknown_question: "warning",
  skipped_external: "info",
  already_applied_on_site: "info",
  failed: "error",
  blocked: "error",
};

/** A status pill. `live` makes the dot pulse: only for things happening or waiting on someone right now. */
export function StatusBadge({ variant, live, title, className, children }: { variant: StatusVariant; live?: boolean; title?: string; className?: string; children: ReactNode }) {
  return (
    <Status variant={variant} title={title} className={className}>
      <StatusIndicator live={live} />
      <StatusLabel>{children}</StatusLabel>
    </Status>
  );
}
export const STAGE_IDS = Object.keys(STAGES) as Stage[];

/** A search box with a magnifying glass inside it. The browser's own search icons are hidden in index.css. */
export function SearchField({ label, placeholder, value, onChange, className = "" }: { label: string; placeholder: string; value: string; onChange: (value: string) => void; className?: string }) {
  return (
    <div role="search" className={`relative ${className}`}>
      <Search aria-hidden className="pointer-events-none absolute top-2.5 left-2.5 size-4 text-soft" />
      <input aria-label={label} type="search" placeholder={placeholder} value={value} onChange={(e) => onChange(e.target.value)} className="field pl-8" />
    </div>
  );
}

/** A total that counts up as it appears. Screen readers get the final number at once. */
export function CountUp({ value, format = (v) => Math.round(v).toLocaleString("en-IN") }: { value: number; format?: (value: number) => string }) {
  const shown = useCountUp(value);
  return (
    <>
      <span aria-hidden>{format(shown)}</span>
      <span className="sr-only">{format(value)}</span>
    </>
  );
}

export function Tag({ tone, children }: { tone: string; children: ReactNode }) {
  return <span className={`inline-flex items-center gap-1.5 rounded px-2 py-0.5 text-sm font-medium whitespace-nowrap ${tone}`}>{children}</span>;
}

/** The first letter of a company name, in a colour that stays the same for that company. */
export function CompanyMark({ name }: { name: string }) {
  const tones = ["bg-brand-tint text-brand-deep", "bg-sky-tint text-sky", "bg-marigold-tint text-marigold-ink", "bg-brick-tint text-brick", "bg-mute-tint text-ink"];
  const tone = tones[[...name].reduce((sum, letter) => sum + letter.codePointAt(0)!, 0) % tones.length];
  return <span aria-hidden className={`grid size-7 shrink-0 place-items-center rounded-md font-semibold ${tone}`}>{[...name][0]?.toUpperCase()}</span>;
}

export function StageTag({ job }: { job: Job }) {
  // Under review and an upcoming interview are waiting on the employer, so their dot pulses.
  if (job.stage) return <StatusBadge variant={STAGES[job.stage].variant} live={job.stage === "under_review" || job.stage === "interview"}>{STAGES[job.stage].label}</StatusBadge>;
  return <ResultTag job={job} />;
}

/** What the automation did with a job, whatever stage the user later moved it to. */
export function ResultTag({ job }: { job: Job }) {
  return <StatusBadge variant={RESULTS[job.status] ?? "default"} live={job.status === "unconfirmed"}>{job.statusLabel}</StatusBadge>;
}

interface CardProps {
  title: string;
  note?: string;
  action?: ReactNode;
  className?: string;
  /** Lets the what's new tour point at this card. */
  tour?: string;
  children: ReactNode;
}
export function Card({ title, note, action, className = "", tour, children }: CardProps) {
  const id = useId();
  return (
    <section aria-labelledby={id} data-tour={tour} className={`card flex min-w-0 flex-col p-5 ${className}`}>
      <header className="mb-3 flex flex-wrap items-start gap-x-3 gap-y-2.5">
        <div className="min-w-0 flex-1 basis-36">
          <h2 id={id} className="text-lg leading-tight font-semibold tracking-[-0.01em]">{title}</h2>
          {note && <p className="text-sm text-soft">{note}</p>}
        </div>
        {action}
      </header>
      {children}
    </section>
  );
}

/** The original card look, kept for the Dashboard. */
export function ClassicCard({ icon: Icon, title, note, action, className = "", tour, children }: CardProps & { icon?: LucideIcon }) {
  const id = useId();
  return (
    <section aria-labelledby={id} data-tour={tour} className={`card flex min-w-0 flex-col p-4 ${className}`}>
      <header className="mb-3 flex flex-wrap items-start gap-x-3 gap-y-2.5">
        {Icon && <Icon aria-hidden className="mt-0.5 size-5 shrink-0 text-brand" strokeWidth={1.75} />}
        <div className="min-w-0 flex-1 basis-36">
          <h2 id={id} className="text-lg leading-tight font-semibold">{title}</h2>
          {note && <p className="text-sm text-soft">{note}</p>}
        </div>
        {action}
      </header>
      {children}
    </section>
  );
}

export function Empty({ children, action }: { children: ReactNode; action?: ReactNode }) {
  return (
    <div className="flex flex-1 flex-col items-start gap-3 py-1 text-soft">
      <p className="max-w-[46ch]">{children}</p>
      {action}
    </div>
  );
}

interface SwitchProps {
  label: string;
  hint?: string;
  checked: boolean;
  onChange: (on: boolean) => void;
  disabled?: boolean;
  inverse?: boolean;
}
export function Switch({ label, hint, checked, onChange, disabled, inverse }: SwitchProps) {
  const id = useId();
  const track = inverse
    ? checked ? "bg-marigold" : "bg-white/45"
    : checked ? "bg-brand" : "bg-edge";
  return (
    <div className="flex items-center justify-between gap-3">
      <label htmlFor={id} className="min-w-0">
        <span className="font-medium">{label}</span>
        {hint && <span id={`${id}-hint`} className={`block text-sm ${inverse ? "text-white/75" : "text-soft"}`}>{hint}</span>}
      </label>
      <button
        id={id}
        type="button"
        role="switch"
        aria-checked={checked}
        aria-describedby={hint && `${id}-hint`}
        disabled={disabled}
        onClick={() => onChange(!checked)}
        className={`h-6 w-11 shrink-0 group rounded-full p-0.5 transition-colors disabled:opacity-60 ${track}`}
      >
        <span className={`block h-5 w-5 rounded-full bg-white transition-all duration-400 ease-spring group-active:w-6 ${checked ? "translate-x-5 group-active:translate-x-4" : ""}`} />
      </button>
    </div>
  );
}

interface FieldProps {
  label: string;
  hint?: string;
  error?: string;
  className?: string;
  children: (props: { id: string; "aria-invalid": boolean; "aria-describedby"?: string }) => ReactNode;
}
export function Field({ label, hint, error, className = "", children }: FieldProps) {
  const id = useId();
  const note = error || hint;
  return (
    <div className={className}>
      <label htmlFor={id} className="mb-1 block font-medium">{label}</label>
      {children({ id, "aria-invalid": !!error, "aria-describedby": note && `${id}-note` })}
      {note && <p id={`${id}-note`} className={`mt-1 text-sm ${error ? "text-brick" : "text-soft"}`}>{note}</p>}
    </div>
  );
}

interface DialogProps {
  title: string;
  /** Called once the closing animation has finished. */
  onClose: () => void;
  children: (close: () => void) => ReactNode;
}
export function Dialog({ title, onClose, children }: DialogProps) {
  const ref = useRef<HTMLDialogElement>(null);
  const id = useId();
  useEffect(() => {
    const dialog = ref.current!;
    if (!dialog.open) dialog.showModal();
  }, []);
  // It stays modal while it fades out, so a quick click cannot reach the page and be lost.
  const close = () => {
    const dialog = ref.current!;
    dialog.dataset.closing = "";
    void Promise.allSettled(dialog.getAnimations().map((animation) => animation.finished)).then(() => dialog.close());
  };
  return (
    <dialog ref={ref} aria-labelledby={id} onClose={onClose} onCancel={(event) => { event.preventDefault(); close(); }} className="window m-auto w-[min(30rem,92vw)] rounded-xl bg-surface p-5 text-ink">
      <div className="mb-4 flex items-start justify-between gap-3">
        <h2 id={id} className="text-xl font-semibold">{title}</h2>
        <button type="button" aria-label="Close" onClick={close} className="rounded p-1 text-soft hover:text-ink">
          <X aria-hidden className="size-5" />
        </button>
      </div>
      {children(close)}
    </dialog>
  );
}

function InterviewDialog({ job, onClose }: { job: Job; onClose: () => void }) {
  const { act } = useStore();
  const [when, setWhen] = useState(job.interviewAt?.slice(0, 16) ?? "");
  return (
    <Dialog title="Schedule interview" onClose={onClose}>
      {(close) => <form
        onSubmit={async (event) => {
          event.preventDefault();
          if (await act(() => api.setStage(job.id, "interview", when), "Interview saved")) close();
        }}
      >
        <p className="mb-4">{job.title}, {job.company}</p>
        <Field label="Date and time">
          {(props) => <input {...props} className="field" type="datetime-local" required value={when} onChange={(e) => setWhen(e.target.value)} />}
        </Field>
        <div className="mt-5 flex justify-end">
          <button className="btn btn-primary">Save interview</button>
        </div>
      </form>}
    </Dialog>
  );
}

export function JobMenu({ job }: { job: Job }) {
  const { act } = useStore();
  const id = useId();
  const button = useRef<HTMLButtonElement>(null);
  const menu = useRef<HTMLDivElement>(null);
  const [scheduling, setScheduling] = useState(false);
  const item = "block w-full rounded px-2.5 py-1.5 text-left hover:bg-paper focus-visible:bg-paper disabled:text-soft";

  // Fixed to the window, so the table's scroll area cannot cut it off.
  const place = (event: React.ToggleEvent) => {
    if (event.newState !== "open") return;
    const at = button.current!.getBoundingClientRect();
    const size = menu.current!.getBoundingClientRect();
    menu.current!.style.left = `${at.right - size.width}px`;
    menu.current!.style.top = `${at.bottom + size.height + 8 > innerHeight ? Math.max(8, at.top - size.height - 4) : at.bottom + 4}px`;
  };
  const run = (action: () => void) => () => {
    menu.current!.hidePopover();
    action();
  };

  return (
    <>
      <button ref={button} type="button" popoverTarget={id} aria-label={`Actions for ${job.title} at ${job.company}`} className="rounded p-1 text-soft hover:bg-paper hover:text-ink">
        <EllipsisVertical aria-hidden className="size-5" />
      </button>
      <div ref={menu} id={id} popover="auto" onToggle={place} className="menu origin-top-right fixed m-0 w-52 rounded-lg border border-line bg-surface p-1.5 text-left text-ink shadow-lg">
        {job.reason && <p className="mb-1.5 border-b border-line px-2.5 pt-1 pb-2 text-sm break-words text-soft">{job.reason}</p>}
        {job.hasLink && <button className={item} onClick={run(() => void act(() => api.openJob(job.id)))}>Open job page</button>}
        <button className={item} onClick={run(() => setScheduling(true))}>Schedule interview</button>
        <p className="mt-1.5 border-t border-line px-2.5 pt-2 pb-1 text-sm text-soft">Move to</p>
        {STAGE_IDS.map((stage) => (
          <button key={stage} className={item} disabled={job.stage === stage} onClick={run(() => void act(() => api.setStage(job.id, stage), `Moved to ${STAGES[stage].label}`))}>
            {STAGES[stage].label}{job.stage === stage && " (current)"}
          </button>
        ))}
        {job.manual && (
          <button className={`${item} mt-1.5 text-brick`} onClick={run(() => void act(() => api.removeApplication(job.id), "Application removed"))}>Remove application</button>
        )}
      </div>
      {scheduling && <InterviewDialog job={job} onClose={() => setScheduling(false)} />}
    </>
  );
}

export function JobTable({ jobs, dateLabel = "Applied on" }: { jobs: Job[]; dateLabel?: string }) {
  const heads = ["Job title", "Company", "Match", "Status", dateLabel];
  return (
    <div className="relative overflow-x-auto">
      <table className="w-full min-w-[640px] text-left">
        <thead>
          <tr className="bg-paper">
            {heads.map((head) => <th key={head} scope="col" className="px-3 py-2 font-medium text-soft first:rounded-l-md">{head}</th>)}
            <th scope="col" className="w-12 rounded-r-md"><span className="sr-only">Actions</span></th>
          </tr>
        </thead>
        <tbody>
          {jobs.map((job) => {
            const date = dateLabel === "Applied on" ? job.appliedOn : job.seenOn;
            return (
              <tr key={job.id} className="border-b border-line last:border-0">
                <td className="max-w-72 truncate px-3 py-2 font-medium" title={job.title}>{job.title}</td>
                <td className="max-w-56 px-3 py-2" title={job.company}>
                  <span className="flex items-center gap-2.5"><CompanyMark name={job.company} /><span className="truncate">{job.company}</span></span>
                </td>
                <td className="px-3 py-2">{job.match ? <Tag tone="bg-brand-tint text-brand-deep">{job.match}</Tag> : <span className="text-soft">Not scored</span>}</td>
                <td className="px-3 py-2" title={job.reason}><StageTag job={job} /></td>
                <td className="px-3 py-2 whitespace-nowrap">{date ? longDate(date) : <span className="text-soft">{job.status === "unconfirmed" ? "Not confirmed" : job.stage && job.stage !== "saved" ? "Earlier" : "Not applied"}</span>}</td>
                <td className="px-2 py-1.5 text-right"><JobMenu job={job} /></td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

export function ActivityChart({ days, height = 160 }: { days: DayCount[]; height?: number }) {
  const [hover, setHover] = useState<number | null>(null);
  const [width, setWidth] = useState(480);
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const observer = new ResizeObserver(([entry]) => setWidth(entry.contentRect.width));
    observer.observe(box.current!);
    return () => observer.disconnect();
  }, []);

  const pad = { left: 30, right: 10, top: 10, bottom: 24 };
  const peak = Math.max(...days.map((d) => d.count));
  const step = [1, 2, 5, 10, 20, 25, 50, 100].find((s) => s * 3 >= peak) ?? Math.ceil(peak / 3);
  const top = step * 3;
  const x = (i: number) => pad.left + (i / (days.length - 1)) * (width - pad.left - pad.right);
  const y = (n: number) => pad.top + (1 - n / top) * (height - pad.top - pad.bottom);
  const line = days.map((d, i) => `${i ? "L" : "M"}${x(i).toFixed(1)},${y(d.count).toFixed(1)}`).join("");
  const labels = [0, 1, 2, 3, 4].map((n) => Math.round((n / 4) * (days.length - 1)));
  const total = days.reduce((sum, d) => sum + d.count, 0);
  const point = hover === null ? undefined : days[hover];

  return (
    <div ref={box} className="relative w-full">
      <svg
        width={width}
        height={height}
        role="img"
        tabIndex={0}
        aria-label={`${plural(total, "application")} sent in the last ${days.length} days, at most ${peak} in one day. Use the arrow keys to read each day.`}
        onKeyDown={(event) => {
          const move = { ArrowLeft: -1, ArrowRight: 1 }[event.key];
          if (!move) return;
          event.preventDefault();
          setHover(Math.min(days.length - 1, Math.max(0, (hover ?? days.length - (move < 0 ? 0 : 1)) + move)));
        }}
        onBlur={() => setHover(null)}
        className="rounded-md"
        onPointerMove={(event) => {
          const at = event.clientX - event.currentTarget.getBoundingClientRect().left;
          const i = Math.round(((at - pad.left) / (width - pad.left - pad.right)) * (days.length - 1));
          setHover(Math.min(days.length - 1, Math.max(0, i)));
        }}
        onPointerLeave={() => setHover(null)}
      >
        {[0, 1, 2, 3].map((n) => (
          <g key={n}>
            <line x1={pad.left} x2={width - pad.right} y1={y(n * step)} y2={y(n * step)} className="stroke-line" />
            <text x={pad.left - 8} y={y(n * step) + 4} textAnchor="end" className="fill-soft text-[12px]">{n * step}</text>
          </g>
        ))}
        {labels.map((i, n) => (
          <text key={i} x={x(i)} y={height - 5} textAnchor={n === 0 ? "start" : n === 4 ? "end" : "middle"} className="fill-soft text-[12px]">{shortDate(days[i].date)}</text>
        ))}
        {/* Keyed by range, so the line draws again when 7, 30 or 90 days is picked. */}
        <path key={`area-${days.length}`} d={`${line}L${x(days.length - 1)},${y(0)}L${x(0)},${y(0)}Z`} className="fade-in fill-brand-tint" />
        <path key={`line-${days.length}`} d={line} pathLength={1} fill="none" strokeWidth={2} strokeLinejoin="round" className="draw-in stroke-brand" />
        {point && <circle cx={x(hover!)} cy={y(point.count)} r={5} strokeWidth={2} className="fill-marigold stroke-ink" />}
      </svg>
      <div aria-live="polite">
        {point && (
          <div className="pointer-events-none absolute top-0 -translate-x-1/2 rounded-md bg-ink px-2.5 py-1 text-sm whitespace-nowrap text-white" style={{ left: Math.min(width - 70, Math.max(70, x(hover!))) }}>
            <strong className="font-semibold">{plural(point.count, "application")}</strong>, {shortDate(point.date)}
          </div>
        )}
      </div>
    </div>
  );
}

export function RangePicker({ value, onChange }: { value: "7" | "30" | "90"; onChange: (value: "7" | "30" | "90") => void }) {
  return (
    <div role="group" aria-label="Period" className="flex rounded-md border border-line p-0.5">
      {(["7", "30", "90"] as const).map((days) => (
        <button key={days} type="button" aria-label={`${days}D, last ${days} days`} aria-pressed={value === days} onClick={() => onChange(days)} className={`h-7 rounded px-2.5 text-sm font-medium ${value === days ? "bg-brand text-white" : "text-soft hover:text-ink"}`}>
          {days}D
        </button>
      ))}
    </div>
  );
}

export function Bars({ items, empty }: { items: { label: string; count: number }[]; empty: string }) {
  if (!items.length) return <Empty>{empty}</Empty>;
  const max = Math.max(...items.map((item) => item.count));
  return (
    <ul className="space-y-2.5">
      {items.map((item) => (
        <li key={item.label}>
          <div className="mb-1 flex justify-between gap-3"><span className="truncate">{item.label}</span><strong className="font-semibold">{item.count}</strong></div>
          <div className="h-2 rounded-sm bg-paper"><div className="grow-in h-2 rounded-sm bg-brand" style={{ width: `${(item.count / max) * 100}%` }} /></div>
        </li>
      ))}
    </ul>
  );
}
