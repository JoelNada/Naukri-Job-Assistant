import { EllipsisVertical, type LucideIcon } from "lucide-react";
import { useEffect, useId, useMemo, useRef, useState, type CSSProperties, type ReactNode } from "react";
import type { ColumnDef } from "@tanstack/react-table";
import { Chip } from "@/components/base/badges/chip";
import { DropdownDivider, DropdownGroup, DropdownItem, DropdownPopover, Dropdown, DropdownTrigger } from "@/components/base/dropdown/dropdown";
import { HintText } from "@/components/base/input/hint-text";
import { Modal, ModalBody, ModalHeader } from "@/components/base/modal/modal";
import { ProgressTrack } from "@/components/base/progress/progress";
import { SegmentedControl, SegmentedControlItem } from "@/components/base/segmented-control/segmented-control";
import { Switch as BoardSwitch } from "@/components/base/switch/switch";
import { Button, Choice, TextInput } from "./kit";
import { DataTable } from "./DataTable";
import { api, type DayCount, type Job, type Stage } from "./api";
import { longDate, plural, shortDate } from "./format";
import { useStore } from "./store";

export const STAGES: Record<Stage, { label: string; tone: string }> = {
  saved: { label: "Saved", tone: "bg-mute-tint text-ink" },
  applied: { label: "Applied", tone: "bg-brand-tint text-brand-deep" },
  under_review: { label: "Under review", tone: "bg-marigold-tint text-marigold-ink" },
  interview: { label: "Interview", tone: "bg-sky-tint text-sky" },
  offer: { label: "Offer", tone: "bg-brand text-white" },
  rejected: { label: "Rejected", tone: "bg-brick-tint text-brick" },
};
export const STAGE_IDS = Object.keys(STAGES) as Stage[];

export function Tag({ tone, children }: { tone: string; children: ReactNode }) {
  return <Chip variant="subtle" className={`gap-1.5 rounded px-2 py-0.5 text-sm font-medium ${tone}`}>{children}</Chip>;
}

/** The first letter of a company name, in a colour that stays the same for that company. */
export function CompanyMark({ name }: { name: string }) {
  const tones = ["bg-brand-tint text-brand-deep", "bg-sky-tint text-sky", "bg-marigold-tint text-marigold-ink", "bg-brick-tint text-brick", "bg-mute-tint text-ink"];
  const tone = tones[[...name].reduce((sum, letter) => sum + letter.codePointAt(0)!, 0) % tones.length];
  return <span aria-hidden className={`grid size-7 shrink-0 place-items-center rounded-md font-semibold ${tone}`}>{[...name][0]?.toUpperCase()}</span>;
}

export function StageTag({ job }: { job: Job }) {
  if (job.stage) return <Tag tone={STAGES[job.stage].tone}>{STAGES[job.stage].label}</Tag>;
  const tone = job.status === "unconfirmed" ? "bg-marigold-tint text-marigold-ink" : "bg-mute-tint text-soft";
  return <Tag tone={tone}>{job.statusLabel}</Tag>;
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
/** On the dark green panel a switch turns marigold when on. */
const ON_DARK = {
  "--color-accent-400": "#ffc24d",
  "--color-accent-500": "#f2b134",
  "--color-accent-600": "#d99a1f",
  "--color-accent-700": "#b37c12",
  "--color-switch-on-chip-start": "#f2b134",
  "--color-switch-on-chip-end": "#d99a1f",
} as CSSProperties;
/** A labelled on/off switch (BoardUI Switch). The whole row toggles it. */
export function Switch({ label, hint, checked, onChange, disabled, inverse }: SwitchProps) {
  const id = useId();
  return (
    <BoardSwitch
      aria-label={label}
      aria-describedby={hint && `${id}-hint`}
      isSelected={checked}
      onChange={onChange}
      isDisabled={disabled}
      style={inverse ? ON_DARK : undefined}
      className="flex w-full flex-row-reverse items-center justify-between gap-3"
    >
      <span className="block min-w-0 text-left">
        <span className={`block font-medium ${inverse ? "text-white" : "text-ink"}`}>{label}</span>
        {hint && <span id={`${id}-hint`} className={`block text-sm font-normal ${inverse ? "text-white/75" : "text-soft"}`}>{hint}</span>}
      </span>
    </BoardSwitch>
  );
}

interface FieldProps {
  label: string;
  hint?: string;
  error?: string;
  className?: string;
  children: (props: { id: string; "aria-invalid": boolean; "aria-describedby"?: string; "aria-labelledby": string }) => ReactNode;
}
/** A label, its control and a hint or error underneath, in BoardUI's label and hint styles. */
export function Field({ label, hint, error, className = "", children }: FieldProps) {
  const id = useId();
  const note = error || hint;
  return (
    <div className={`flex flex-col gap-1 ${className}`}>
      <label id={`${id}-label`} htmlFor={id} className="text-body-medium text-text-primary">{label}</label>
      {children({ id, "aria-invalid": !!error, "aria-describedby": note && `${id}-note`, "aria-labelledby": `${id}-label` })}
      {note && <HintText id={`${id}-note`} isInvalid={!!error} className={error ? "text-brick" : "text-soft"}>{note}</HintText>}
    </div>
  );
}

interface DialogProps {
  title: string;
  /** Called once the closing animation has finished. */
  onClose: () => void;
  children: (close: () => void) => ReactNode;
}
/** A window over the page (BoardUI Modal). Escape, the close button or a click outside closes it. */
export function Dialog({ title, onClose, children }: DialogProps) {
  // Closing hands straight back to the owner. Waiting for a closing animation first meant a quick
  // second click (open, Escape, open again) landed on a dialog that was about to vanish.
  const close = () => onClose();
  return (
    <Modal isOpen onOpenChange={(open) => { if (!open) close(); }} size="md" className="text-ink">
      <ModalHeader title={<span className="text-xl font-semibold text-ink">{title}</span>} />
      <ModalBody className="text-base text-ink">{children(close)}</ModalBody>
    </Modal>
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
          {(props) => <TextInput {...props} type="datetime-local" required value={when} onChange={(e) => setWhen(e.target.value)} />}
        </Field>
        <div className="mt-5 flex justify-end">
          <Button type="submit" variant="primary">Save interview</Button>
        </div>
      </form>}
    </Dialog>
  );
}

/** The ⋮ menu on a job row (BoardUI Dropdown): open it, schedule an interview, move it to a stage. */
export function JobMenu({ job }: { job: Job }) {
  const { act } = useStore();
  const [open, setOpen] = useState(false);
  const [scheduling, setScheduling] = useState(false);
  const run = (action: () => void) => () => {
    setOpen(false);
    action();
  };
  return (
    <>
      <Dropdown isOpen={open} onOpenChange={setOpen}>
        <DropdownTrigger aria-label={`Actions for ${job.title} at ${job.company}`} className="rounded p-1 text-soft hover:bg-paper hover:text-ink">
          <EllipsisVertical aria-hidden className="size-5" />
        </DropdownTrigger>
        <DropdownPopover aria-label={`Actions for ${job.title}`} placement="bottom end" variant="compact" className="w-56 text-ink">
          {job.reason && <p className="px-2 pt-1 pb-1 text-sm break-words text-soft">{job.reason}</p>}
          {job.reason && <DropdownDivider />}
          <DropdownGroup>
            {job.hasLink && <DropdownItem onSelect={run(() => void act(() => api.openJob(job.id)))}>Open job page</DropdownItem>}
            <DropdownItem onSelect={run(() => setScheduling(true))}>Schedule interview</DropdownItem>
          </DropdownGroup>
          <DropdownDivider />
          <DropdownGroup label="Move to">
            {STAGE_IDS.map((stage) =>
              job.stage === stage ? (
                <DropdownItem key={stage} selected>{STAGES[stage].label} (current)</DropdownItem>
              ) : (
                <DropdownItem key={stage} onSelect={run(() => void act(() => api.setStage(job.id, stage), `Moved to ${STAGES[stage].label}`))}>{STAGES[stage].label}</DropdownItem>
              ),
            )}
          </DropdownGroup>
          {job.manual && (
            <>
              <DropdownDivider />
              <DropdownItem className="text-brick" onSelect={run(() => void act(() => api.removeApplication(job.id), "Application removed"))}>Remove application</DropdownItem>
            </>
          )}
        </DropdownPopover>
      </Dropdown>
      {scheduling && <InterviewDialog job={job} onClose={() => setScheduling(false)} />}
    </>
  );
}

const NOT_APPLIED = "__none";

/** The status of one job as a dropdown: picking a stage moves the job there straight away. */
export function StatusSelect({ job }: { job: Job }) {
  const { act } = useStore();
  const tone = job.stage ? STAGES[job.stage].tone : job.status === "unconfirmed" ? "bg-marigold-tint text-marigold-ink" : "bg-mute-tint text-soft";
  return (
    <Choice
      aria-label={`Status of ${job.title} at ${job.company}`}
      size="sm"
      value={job.stage ?? NOT_APPLIED}
      onChange={(stage) => {
        if (stage !== NOT_APPLIED && stage !== job.stage) void act(() => api.setStage(job.id, stage as Stage), `Moved to ${STAGES[stage as Stage].label}`);
      }}
      options={[
        ...(job.stage ? [] : [{ value: NOT_APPLIED, label: job.statusLabel }]),
        ...STAGE_IDS.map((id) => ({ value: id, label: STAGES[id].label })),
      ]}
      className="w-40"
      triggerClassName={`rounded-md border-transparent font-medium shadow-none hover:border-transparent hover:shadow-none ${tone}`}
    />
  );
}

const matchNumber = (job: Job) => Number.parseInt(job.match, 10) || 0;
const stageOrder = (job: Job) => (job.stage ? STAGE_IDS.indexOf(job.stage) : -1);

/** Jobs as a sortable, paged table with a status dropdown on every row. */
export function JobTable({ jobs, dateLabel = "Applied on", pageSize, columnPicker, toolbar }: { jobs: Job[]; dateLabel?: string; pageSize?: number; columnPicker?: boolean; toolbar?: ReactNode }) {
  const showPortal = new Set(jobs.map((j) => j.platform)).size > 1;
  const dateOf = (job: Job) => (dateLabel === "Applied on" ? job.appliedOn : job.seenOn);
  const columns = useMemo<ColumnDef<Job, unknown>[]>(() => [
    {
      id: "title",
      header: "Job title",
      accessorFn: (job) => job.title.toLowerCase(),
      cell: ({ row: { original: job } }) => <span className="block max-w-72 truncate font-medium" title={job.title}>{job.title}</span>,
      meta: { label: "Job title", fixed: true },
    },
    {
      id: "company",
      header: "Company",
      accessorFn: (job) => job.company.toLowerCase(),
      cell: ({ row: { original: job } }) => (
        <span className="flex max-w-56 items-center gap-2.5" title={job.company}>
          <CompanyMark name={job.company} />
          <span className="truncate">{job.company}</span>
          {showPortal && job.platformLabel && <Tag tone="bg-paper text-soft">{job.platformLabel}</Tag>}
        </span>
      ),
      meta: { label: "Company" },
    },
    {
      id: "match",
      header: "Match",
      accessorFn: matchNumber,
      sortDescFirst: true,
      cell: ({ row: { original: job } }) => (job.match ? <Tag tone="bg-brand-tint text-brand-deep">{job.match}</Tag> : <span className="text-soft">Not scored</span>),
      meta: { label: "Match" },
    },
    {
      id: "status",
      header: "Status",
      accessorFn: stageOrder,
      cell: ({ row: { original: job } }) => <span title={job.reason || undefined}><StatusSelect job={job} /></span>,
      meta: { label: "Status" },
    },
    {
      id: "date",
      header: dateLabel,
      accessorFn: (job) => dateOf(job) ?? "",
      sortDescFirst: true,
      cell: ({ row: { original: job } }) => {
        const date = dateOf(job);
        return date ? <span className="whitespace-nowrap">{longDate(date)}</span> : <span className="text-soft">{job.status === "unconfirmed" ? "Not confirmed" : job.stage && job.stage !== "saved" ? "Earlier" : "Not applied"}</span>;
      },
      meta: { label: dateLabel },
    },
    {
      id: "actions",
      header: () => <span className="sr-only">Actions</span>,
      enableSorting: false,
      enableHiding: false,
      cell: ({ row: { original: job } }) => <JobMenu job={job} />,
      meta: { className: "w-12 text-right" },
    },
  ], [dateLabel, showPortal]);
  return <DataTable label="Jobs" data={jobs} columns={columns} rowId={(job) => job.id} pageSize={pageSize} columnPicker={columnPicker} toolbar={toolbar} />;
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
        <path d={`${line}L${x(days.length - 1)},${y(0)}L${x(0)},${y(0)}Z`} className="fill-brand-tint" />
        <path d={line} fill="none" strokeWidth={2} strokeLinejoin="round" className="stroke-brand" />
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

/** 7, 30 or 90 days (BoardUI Segmented Control). */
export function RangePicker({ value, onChange }: { value: "7" | "30" | "90"; onChange: (value: "7" | "30" | "90") => void }) {
  return (
    <SegmentedControl
      aria-label="Period"
      selectedKeys={[value]}
      onSelectionChange={(keys) => {
        const [key] = [...keys];
        if (key) onChange(String(key) as "7" | "30" | "90");
      }}
    >
      {(["7", "30", "90"] as const).map((days) => (
        <SegmentedControlItem key={days} id={days} aria-label={`${days}D, last ${days} days`} className="text-sm">{days}D</SegmentedControlItem>
      ))}
    </SegmentedControl>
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
          <ProgressTrack percentage={(item.count / max) * 100} size="sm" />
        </li>
      ))}
    </ul>
  );
}
