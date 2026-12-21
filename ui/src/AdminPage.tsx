import {
  Activity,
  ArrowLeft,
  Bell,
  CircleAlert,
  Crown,
  Download,
  Ellipsis,
  FileText,
  Gauge,
  History,
  House,
  KeyRound,
  ListChecks,
  Megaphone,
  Rocket,
  Search,
  ShieldCheck,
  TrendingDown,
  TrendingUp,
  UserPlus,
  Users,
  Zap,
  type LucideIcon,
} from "lucide-react";
import { useEffect, useRef, useState, type CSSProperties, type ReactNode } from "react";
import { Kbd } from "@/components/base/kbd/kbd";
import { Card, RangePicker, Tag } from "./components";
import { Button, Choice, TextArea, TextInput } from "./kit";
import { riseIn } from "./motion";

type StatusVariant = "default" | "success" | "error" | "warning" | "info";
const TONES: Record<StatusVariant, string> = {
  default: "bg-mute-tint text-soft",
  success: "bg-brand-tint text-brand-deep",
  error: "bg-brick-tint text-brick",
  warning: "bg-marigold-tint text-marigold-ink",
  info: "bg-sky-tint text-sky",
};
const DOTS: Record<StatusVariant, string> = { default: "bg-soft", success: "bg-brand", error: "bg-brick", warning: "bg-marigold", info: "bg-sky" };

/** A status tag with a dot; the dot pulses when something needs attention now. */
function StatusBadge({ variant, live, className = "", children }: { variant: StatusVariant; live?: boolean; className?: string; children: ReactNode }) {
  return (
    <span className={`inline-flex ${className}`}>
      <Tag tone={TONES[variant]}>
        <span aria-hidden className={`size-1.5 rounded-full ${DOTS[variant]} ${live ? "motion-safe:animate-pulse" : ""}`} />
        {children}
      </Tag>
    </span>
  );
}

function CountUp({ value, format = (v) => v.toLocaleString("en-IN") }: { value: number; format?: (value: number) => string }) {
  return <>{format(value)}</>;
}

/**
 * The app builders' dashboard. It opens only for the Gmail accounts listed in core/admins.py, and its numbers
 * come from Supabase (supabase/migrations/0003_installs_and_admin.sql), which answers only those same accounts.
 * Each install reports its version and run counts there, never job details.
 */
export interface AdminUser {
  id: string;
  /** Known once the user connects Gmail; until then the install is anonymous. */
  name: string | null;
  email: string | null;
  version: string;
  status: "active" | "idle" | "problem";
  installs: number;
  runs7d: number;
  applied7d: number;
  lastActive: string;
  problem?: string;
}
export interface AdminEvent {
  time: string;
  kind: "install" | "gmail" | "run" | "problem" | "update";
  text: string;
}
export interface AdminIssue {
  level: "high" | "medium" | "low";
  title: string;
  detail: string;
  time: string;
}
type Trend = { value: number; previous: number };
export interface AdminData {
  kpis: { users: Trend; active: Trend; installs: Trend; runs: Trend; success: Trend; issues: Trend };
  /** One entry a day, oldest first; the last 90 days. */
  days: { date: string; installs: number; active: number }[];
  health: { label: string; value: number }[];
  versions: { label: string; count: number }[];
  problems: { label: string; count: number }[];
  users: AdminUser[];
  events: AdminEvent[];
  issues: AdminIssue[];
  latestRelease: { version: string; published: string; onLatest: number };
}

const NAV: [string, string, LucideIcon][] = [
  ["overview", "Dashboard", House],
  ["users", "Users", Users],
  ["runs", "Automation runs", Zap],
  ["health", "System health", Gauge],
];
const TOOLS: [string, string, LucideIcon][] = [
  ["announce", "Announcements", Megaphone],
  ["releases", "Releases", Rocket],
  ["access", "Admins", KeyRound],
  ["activity", "Audit log", History],
];

const STATUS: Record<AdminUser["status"], [string, StatusVariant]> = {
  active: ["Active", "success"],
  idle: ["Idle", "default"],
  problem: ["Needs help", "error"],
};
const LEVEL: Record<AdminIssue["level"], [string, StatusVariant]> = {
  high: ["High", "error"],
  medium: ["Medium", "warning"],
  low: ["Low", "info"],
};
const EVENT: Record<AdminEvent["kind"], [LucideIcon, string]> = {
  install: [Download, "bg-sky-tint text-sky"],
  gmail: [ShieldCheck, "bg-brand-tint text-brand-deep"],
  run: [Zap, "bg-brand-tint text-brand-deep"],
  problem: [CircleAlert, "bg-brick-tint text-brick"],
  update: [Rocket, "bg-marigold-tint text-marigold-ink"],
};
const DONUT = ["#0d5c4a", "#f2b134", "#265a8f", "#a83426", "#7c8d86"];

const jump = (id: string) => document.getElementById(`admin-${id}`)?.scrollIntoView({ behavior: "smooth", block: "start" });

function Logo() {
  return (
    <svg aria-hidden className="size-10 shrink-0" viewBox="0 0 48 48" fill="none">
      <rect width="48" height="48" rx="11" fill="#ffffff" fillOpacity="0.1" />
      <path d="M17 16v-2.5a3.5 3.5 0 0 1 3.5-3.5h5a3.5 3.5 0 0 1 3.5 3.5V16" stroke="#f2b134" strokeWidth="3.5" />
      <rect x="7" y="15.5" width="32" height="23" rx="5" fill="#f2b134" />
      <path d="m15.5 26 7.5 7.5L41.5 14" stroke="#0a4639" strokeWidth="10" strokeLinejoin="round" strokeLinecap="round" />
      <path d="m15.5 26 7.5 7.5L41.5 14" stroke="#fff" strokeWidth="4.5" strokeLinejoin="round" strokeLinecap="round" />
    </svg>
  );
}

function SideNav({ current, version, healthy }: { current: string; version?: string; healthy: boolean }) {
  const item = ([id, label, Icon]: [string, string, LucideIcon]) => (
    <button key={id} type="button" aria-current={current === id ? "true" : undefined} onClick={() => jump(id)} className={`flex h-10 w-full items-center gap-3 rounded-lg px-3 text-left font-medium ${current === id ? "bg-white/12 text-white" : "text-white/70 hover:bg-white/8 hover:text-white"}`}>
      <Icon aria-hidden className="size-[18px] shrink-0" strokeWidth={1.75} />{label}
    </button>
  );
  return (
    <aside className="sticky top-0 hidden h-screen w-60 shrink-0 flex-col bg-brand-deep p-4 text-white lg:flex">
      <div className="mb-6 flex items-center gap-2.5 px-1">
        <Logo />
        <div className="leading-tight"><p className="font-semibold">Naukri Job Assistant</p><p className="text-sm text-white/65">Admin</p></div>
      </div>
      <p className="mb-1.5 px-3 text-xs font-semibold tracking-wide text-white/50 uppercase">Overview</p>
      <nav aria-label="Admin sections" className="space-y-0.5">{NAV.map(item)}</nav>
      <p className="mt-5 mb-1.5 px-3 text-xs font-semibold tracking-wide text-white/50 uppercase">Admin tools</p>
      <nav aria-label="Admin tools" className="space-y-0.5">{TOOLS.map(item)}</nav>
      <div className="mt-auto rounded-xl bg-white/8 p-3.5">
        <p className="text-sm font-semibold">System status</p>
        <p className="mt-1 flex items-center gap-2 text-sm text-white/80">
          <span aria-hidden className={`size-2 rounded-full ${healthy ? "bg-[#9fdc6a]" : "bg-marigold"}`} />
          {healthy ? "All systems working" : "Something needs a look"}
        </p>
      </div>
      <p className="mt-3 px-1 text-sm text-white/50">{version ? `v${version} · ` : ""}Admin</p>
    </aside>
  );
}

interface TopBarProps {
  name: string;
  onExit?: () => void;
  range: "7" | "30" | "90";
  setRange: (r: "7" | "30" | "90") => void;
  search: string;
  setSearch: (s: string) => void;
}
function TopBar({ name, onExit, range, setRange, search, setSearch }: TopBarProps) {
  const box = useRef<HTMLInputElement>(null);
  useEffect(() => {
    const focus = (event: KeyboardEvent) => {
      if (event.ctrlKey && event.key.toLowerCase() === "k") {
        event.preventDefault();
        box.current?.focus();
      }
    };
    window.addEventListener("keydown", focus);
    return () => window.removeEventListener("keydown", focus);
  }, []);
  return (
    <header className="sticky top-0 z-10 flex h-16 shrink-0 items-center gap-3 border-b border-line bg-surface/95 px-4 backdrop-blur sm:px-6">
      {onExit && <Button variant="secondary" type="button" onClick={onExit} leadingIcon={ArrowLeft}>Back to app</Button>}
      <h1 className="flex items-center gap-2 text-lg font-semibold"><Crown aria-hidden className="size-5 text-marigold" />Admin dashboard</h1>
      <div className="ml-auto hidden md:block"><RangePicker value={range} onChange={setRange} /></div>
      <div role="search" className="relative w-64 max-md:hidden">
        <TextInput ref={box} value={search} onChange={(e) => { setSearch(e.target.value); jump("users"); }} type="text" aria-label="Search users" placeholder="Search users, versions" aria-keyshortcuts="Control+K" leadingIcon={Search} fieldClassName="pr-14" />
        <Kbd aria-hidden className="pointer-events-none absolute top-2 right-2">Ctrl K</Kbd>
      </div>
      <button type="button" aria-label="Issues and alerts" onClick={() => jump("activity")} className="relative rounded-md p-1.5 hover:bg-paper max-md:ml-auto">
        <Bell aria-hidden className="size-5" strokeWidth={1.75} />
        <span aria-hidden className="absolute top-1 right-1 size-2.5 rounded-full border-2 border-surface bg-brick" />
      </button>
      <span title={name} className="grid size-9 shrink-0 place-items-center rounded-full bg-brand font-semibold text-white">{name[0]?.toUpperCase() ?? "A"}</span>
    </header>
  );
}

function change({ value, previous }: Trend) {
  return previous ? Math.round(((value - previous) / previous) * 1000) / 10 : 0;
}

interface KpiProps {
  icon: LucideIcon;
  tone: string;
  label: string;
  trend: Trend;
  format?: (v: number) => string;
  lowerIsBetter?: boolean;
}
function Kpi({ icon: Icon, tone, label, trend, format = (v) => Math.round(v).toLocaleString("en-IN"), lowerIsBetter }: KpiProps) {
  const delta = change(trend);
  const good = lowerIsBetter ? delta <= 0 : delta >= 0;
  const Arrow = delta >= 0 ? TrendingUp : TrendingDown;
  return (
    <div className="card flex flex-col gap-3 p-4">
      <div className="flex items-center gap-2.5">
        <span aria-hidden className={`grid size-9 place-items-center rounded-lg ${tone}`}><Icon className="size-[18px]" strokeWidth={2} /></span>
        <p className="text-sm font-medium text-soft">{label}</p>
      </div>
      <p className="text-[1.75rem] leading-none font-semibold tracking-[-0.02em]"><CountUp value={trend.value} format={format} /></p>
      <p className="flex items-center gap-1 text-sm">
        <span className={`inline-flex items-center gap-0.5 font-semibold ${good ? "text-brand" : "text-brick"}`}><Arrow aria-hidden className="size-3.5" />{Math.abs(delta)}%</span>
        <span className="text-soft">vs last period</span>
      </p>
    </div>
  );
}

/** New installs as bars and active users as a line, one point a day. */
function GrowthChart({ days }: { days: AdminData["days"] }) {
  const w = 640, h = 220, pad = { l: 34, r: 8, t: 10, b: 24 };
  const top = Math.max(1, ...days.map((d) => d.active));
  const peakInstalls = Math.max(1, ...days.map((d) => d.installs));
  const step = (w - pad.l - pad.r) / days.length;
  const y = (v: number) => pad.t + (h - pad.t - pad.b) * (1 - v / top);
  const barHeight = (v: number) => (h - pad.t - pad.b) * (v / peakInstalls) * 0.55;
  const line = days.map((d, i) => `${i ? "L" : "M"}${(pad.l + step * (i + 0.5)).toFixed(1)},${y(d.active).toFixed(1)}`).join(" ");
  const ticks = [0, 0.5, 1].map((f) => Math.round(top * f));
  const labelEvery = Math.ceil(days.length / 7);
  const [hover, setHover] = useState<number | null>(null);
  const shown = Math.min(hover ?? days.length - 1, days.length - 1);
  return (
    <div>
      <div className="mb-2 flex flex-wrap gap-x-5 gap-y-1 text-sm">
        <span className="flex items-center gap-1.5"><span aria-hidden className="size-2.5 rounded-sm bg-marigold" />New installs</span>
        <span className="flex items-center gap-1.5"><span aria-hidden className="h-0.5 w-4 rounded bg-brand" />Active users</span>
        <span className="ml-auto text-soft">{days[shown]?.date}: <strong className="text-ink">{days[shown]?.installs}</strong> installs, <strong className="text-ink">{days[shown]?.active}</strong> active</span>
      </div>
      <svg role="img" aria-label={`Active users and new installs over the last ${days.length} days`} viewBox={`0 0 ${w} ${h}`} className="h-auto w-full" onMouseLeave={() => setHover(null)}>
        {ticks.map((t) => (
          <g key={t}>
            <line x1={pad.l} x2={w - pad.r} y1={y(t)} y2={y(t)} stroke="#d5ddd9" strokeDasharray={t ? "3 4" : undefined} />
            <text x={pad.l - 6} y={y(t) + 4} textAnchor="end" fontSize="11" fill="#52665f">{t}</text>
          </g>
        ))}
        {days.map((d, i) => (
          <g key={`${days.length}-${d.date}`} onMouseEnter={() => setHover(i)}>
            <rect x={pad.l + step * i} y={pad.t} width={step} height={h - pad.t - pad.b} fill={hover === i ? "#edf1ef" : "transparent"} />
            <rect x={pad.l + step * i + step * 0.2} y={h - pad.b - barHeight(d.installs)} width={step * 0.6} height={barHeight(d.installs)} rx={Math.min(3, step * 0.2)} fill="#f2b134" className="grow-up" style={{ "--i": Math.min(i, 30) } as CSSProperties} />
            {i % labelEvery === 0 && <text x={pad.l + step * (i + 0.5)} y={h - 6} textAnchor="middle" fontSize="11" fill="#52665f">{d.date}</text>}
          </g>
        ))}
        <path key={days.length} d={line} pathLength={1} className="draw-in" fill="none" stroke="#0d5c4a" strokeWidth="2.5" strokeLinejoin="round" strokeLinecap="round" pointerEvents="none" />
        <circle cx={pad.l + step * (shown + 0.5)} cy={y(days[shown]?.active ?? 0)} r="4.5" fill="#fff" stroke="#0d5c4a" strokeWidth="2.5" pointerEvents="none" />
      </svg>
    </div>
  );
}

function Meter({ label, value }: { label: string; value: number }) {
  const tone = value >= 90 ? "bg-brand" : value >= 70 ? "bg-marigold" : "bg-brick";
  return (
    <li>
      <div className="mb-1 flex justify-between gap-3"><span>{label}</span><strong className="font-semibold">{value}%</strong></div>
      <div className="h-2 rounded-full bg-paper"><div className={`grow-in h-2 rounded-full ${tone}`} style={{ width: `${value}%` }} /></div>
    </li>
  );
}

function Donut({ items }: { items: { label: string; count: number }[] }) {
  const total = items.reduce((s, i) => s + i.count, 0) || 1;
  let start = 0;
  const stops = items.map((item, n) => {
    const end = start + (item.count / total) * 100;
    const stop = `${DONUT[n % DONUT.length]} ${start}% ${end}%`;
    start = end;
    return stop;
  });
  return (
    <div className="flex flex-wrap items-center gap-5">
      <div role="img" aria-label={items.map((i) => `${i.label}: ${i.count}`).join(", ")} className="spin-in grid size-36 shrink-0 place-items-center rounded-full" style={{ background: `conic-gradient(${stops.join(", ")})` }}>
        <div className="grid size-24 place-items-center rounded-full bg-surface text-center">
          <div><p className="text-2xl leading-none font-semibold">{total}</p><p className="text-sm text-soft">users</p></div>
        </div>
      </div>
      <ul className="min-w-36 flex-1 space-y-2">
        {items.map((item, n) => (
          <li key={item.label} className="flex items-center gap-2">
            <span aria-hidden className="size-2.5 rounded-sm" style={{ background: DONUT[n % DONUT.length] }} />
            <span className="flex-1 truncate">{item.label}</span>
            <strong className="font-semibold">{Math.round((item.count / total) * 100)}%</strong>
          </li>
        ))}
      </ul>
    </div>
  );
}

function ActivityList({ events }: { events: AdminEvent[] }) {
  return (
    <ol className="space-y-3">
      {events.map((e, i) => {
        const [Icon, tone] = EVENT[e.kind];
        return (
          <li key={i} className="flex items-start gap-3">
            <span aria-hidden className={`grid size-8 shrink-0 place-items-center rounded-lg ${tone}`}><Icon className="size-4" /></span>
            <div className="min-w-0 flex-1"><p className="leading-snug">{e.text}</p><p className="text-sm text-soft">{e.time}</p></div>
          </li>
        );
      })}
    </ol>
  );
}

const TABS = ["Users", "Needs help", "Recent activity"] as const;

function UsersTable({ users, events, search }: { users: AdminUser[]; events: AdminEvent[]; search: string }) {
  const [tab, setTab] = useState<(typeof TABS)[number]>("Users");
  const [status, setStatus] = useState<"all" | AdminUser["status"]>("all");
  const [version, setVersion] = useState("all");
  const versions = [...new Set(users.map((u) => u.version))];
  const shown = users.filter(
    (u) =>
      (tab !== "Needs help" || u.status === "problem") &&
      (status === "all" || u.status === status) &&
      (version === "all" || u.version === version) &&
      `${u.name ?? ""} ${u.email ?? ""} ${u.id} ${u.version}`.toLowerCase().includes(search.toLowerCase()),
  );
  const exportCsv = () => {
    const rows = [
      ["Install", "Name", "Email", "Version", "Status", "Runs (7D)", "Applications (7D)", "Last active"],
      ...shown.map((u) => [u.id, u.name ?? "", u.email ?? "", u.version, STATUS[u.status][0], u.runs7d, u.applied7d, u.lastActive]),
    ];
    const link = document.createElement("a");
    link.href = URL.createObjectURL(new Blob([rows.map((r) => r.map((c) => `"${String(c).replaceAll('"', '""')}"`).join(",")).join("\n")], { type: "text/csv" }));
    link.download = "users.csv";
    link.click();
  };
  return (
    <section id="admin-users" aria-labelledby="admin-users-title" className="card scroll-mt-20 p-5">
      <h2 id="admin-users-title" className="sr-only">Users</h2>
      <div className="mb-4 flex flex-wrap items-center gap-3">
        <div role="tablist" aria-label="Show" className="flex gap-1 border-b border-line">
          {TABS.map((t) => (
            <button key={t} type="button" role="tab" aria-selected={tab === t} onClick={() => setTab(t)} className={`-mb-px border-b-2 px-3 pb-2 font-medium ${tab === t ? "border-brand text-brand" : "border-transparent text-soft hover:text-ink"}`}>{t}</button>
          ))}
        </div>
        {tab !== "Recent activity" && (
          <div className="ml-auto flex flex-wrap gap-2">
            <Choice aria-label="Status" value={status} onChange={(v) => setStatus(v as typeof status)} options={[{ value: "all", label: "All statuses" }, ...Object.entries(STATUS).map(([id, [label]]) => ({ value: id, label }))]} />
            <Choice aria-label="Version" value={version} onChange={setVersion} options={[{ value: "all", label: "All versions" }, ...versions.map((v) => ({ value: v, label: v }))]} />
            <Button variant="secondary" type="button" onClick={exportCsv} leadingIcon={Download}>Export</Button>
          </div>
        )}
      </div>
      {tab === "Recent activity" ? (
        <ActivityList events={events} />
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full min-w-[720px] text-left">
            <thead className="text-sm text-soft">
              <tr className="border-b border-line">
                {["User", "Version", "Status", "Installs", "Runs (7D)", "Applications (7D)", "Last active", ""].map((h) => (
                  <th key={h} scope="col" className="py-2 pr-3 font-medium">{h || <span className="sr-only">Actions</span>}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {shown.map((u) => (
                <tr key={u.id} className="border-b border-line last:border-0 hover:bg-paper/60">
                  <td className="py-2.5 pr-3">
                    <div className="flex items-center gap-2.5">
                      <span aria-hidden className="grid size-8 shrink-0 place-items-center rounded-full bg-brand-tint font-semibold text-brand-deep">{(u.name ?? "?")[0]}</span>
                      <div className="min-w-0"><p className="truncate font-medium">{u.name ?? `Install ${u.id}`}</p><p className="truncate text-sm text-soft">{u.email ?? "Gmail not connected"}</p></div>
                    </div>
                  </td>
                  <td className="py-2.5 pr-3">{u.version}</td>
                  <td className="py-2.5 pr-3"><StatusBadge variant={STATUS[u.status][1]} live={u.status === "problem"}>{STATUS[u.status][0]}</StatusBadge>{u.problem && <p className="mt-0.5 text-sm text-brick">{u.problem}</p>}</td>
                  <td className="py-2.5 pr-3">{u.installs}</td>
                  <td className="py-2.5 pr-3">{u.runs7d}</td>
                  <td className="py-2.5 pr-3">{u.applied7d}</td>
                  <td className="py-2.5 pr-3 whitespace-nowrap text-soft">{u.lastActive}</td>
                  <td className="py-2.5 text-right"><button type="button" aria-label={`More for ${u.name ?? u.id}`} className="rounded-md p-1.5 text-soft hover:bg-paper hover:text-ink"><Ellipsis aria-hidden className="size-4" /></button></td>
                </tr>
              ))}
            </tbody>
          </table>
          {!shown.length && <p className="py-8 text-center text-soft">No users match.</p>}
          <p className="mt-3 text-sm text-soft">Showing {shown.length} of {users.length} users</p>
        </div>
      )}
    </section>
  );
}

function ToolTile({ icon: Icon, title, note, onClick }: { icon: LucideIcon; title: string; note: string; onClick?: () => void }) {
  return (
    <button type="button" onClick={onClick} className="press lift flex items-start gap-3 rounded-xl border border-line p-3.5 text-left hover:border-brand hover:bg-brand-tint/40">
      <span aria-hidden className="grid size-9 shrink-0 place-items-center rounded-lg bg-brand-tint text-brand-deep"><Icon className="size-[18px]" /></span>
      <span><span className="block font-semibold">{title}</span><span className="block text-sm text-soft">{note}</span></span>
    </button>
  );
}

interface AdminPageProps {
  data: AdminData;
  adminName?: string;
  version?: string;
  /** True until real numbers come from Supabase. */
  sample?: boolean;
  onExit?: () => void;
}
export function AdminPage({ data, adminName = "Admin", version, sample, onExit }: AdminPageProps) {
  const [range, setRange] = useState<"7" | "30" | "90">("7");
  const [search, setSearch] = useState("");
  const [current, setCurrent] = useState("overview");
  const main = useRef<HTMLDivElement>(null);
  useEffect(() => {
    // Lights up the sidebar entry for the section in view.
    const seen = new IntersectionObserver(
      (entries) => {
        const top = entries.filter((e) => e.isIntersecting).sort((a, b) => a.boundingClientRect.top - b.boundingClientRect.top)[0];
        if (top) setCurrent(top.target.id.replace("admin-", ""));
      },
      { rootMargin: "-80px 0px -60% 0px" },
    );
    main.current?.querySelectorAll("[id^=admin-]").forEach((el) => seen.observe(el));
    if (main.current) riseIn(main.current);
    return () => seen.disconnect();
  }, []);
  const { kpis } = data;
  const days = data.days.slice(-Number(range));
  const healthy = data.health.every((h) => h.value >= 90);
  const topProblem = Math.max(1, ...data.problems.map((x) => x.count));
  return (
    <div className="flex min-h-full bg-paper">
      <SideNav current={current} version={version} healthy={healthy} />
      <div className="flex min-w-0 flex-1 flex-col">
        <TopBar name={adminName} onExit={onExit} range={range} setRange={setRange} search={search} setSearch={setSearch} />
        <div ref={main} className="mx-auto w-full max-w-[1480px] space-y-5 p-4 sm:p-6">
          {sample && (
            <p role="note" className="flex items-center gap-2 rounded-lg bg-marigold-tint px-4 py-2.5 text-marigold-ink">
              <CircleAlert aria-hidden className="size-4 shrink-0" />These are sample numbers. Real ones appear once the app is connected to Supabase.
            </p>
          )}
          <section id="admin-overview" aria-label="Key numbers" className="grid scroll-mt-20 grid-cols-2 gap-4 md:grid-cols-3 xl:grid-cols-6">
            <Kpi icon={Users} tone="bg-brand-tint text-brand-deep" label="Total users" trend={kpis.users} />
            <Kpi icon={Activity} tone="bg-sky-tint text-sky" label="Active users" trend={kpis.active} />
            <Kpi icon={Download} tone="bg-marigold-tint text-marigold-ink" label="New installs" trend={kpis.installs} />
            <Kpi icon={Zap} tone="bg-brand-tint text-brand-deep" label="Automation runs" trend={kpis.runs} />
            <Kpi icon={ListChecks} tone="bg-brand-tint text-brand-deep" label="Success rate" trend={kpis.success} format={(v) => `${v.toFixed(1)}%`} />
            <Kpi icon={CircleAlert} tone="bg-brick-tint text-brick" label="Open issues" trend={kpis.issues} lowerIsBetter />
          </section>

          <div className="grid gap-5 xl:grid-cols-[minmax(0,1fr)_360px]">
            <Card title="User growth and activity" note={`Last ${range} days`} action={<div className="md:hidden"><RangePicker value={range} onChange={setRange} /></div>}>
              <GrowthChart days={days} />
            </Card>
            <div className="grid gap-5">
              <section id="admin-health" className="scroll-mt-20">
                <Card title="System health" note="Across all installs, last 7 days">
                  <ul className="space-y-3">{data.health.map((h) => <Meter key={h.label} {...h} />)}</ul>
                </Card>
              </section>
              <Card title="Quick actions">
                <div className="grid grid-cols-2 gap-2">
                  <Button variant="secondary" type="button" onClick={() => jump("announce")} leadingIcon={Megaphone}>Announce</Button>
                  <Button variant="secondary" type="button" onClick={() => jump("releases")} leadingIcon={Rocket}>Releases</Button>
                  <Button variant="secondary" type="button" onClick={() => jump("users")} leadingIcon={Download}>Export users</Button>
                  <Button variant="secondary" type="button" onClick={() => jump("access")} leadingIcon={UserPlus}>Add admin</Button>
                </div>
              </Card>
            </div>
          </div>

          <div className="grid gap-5 xl:grid-cols-[minmax(0,1fr)_360px]">
            <UsersTable users={data.users} events={data.events} search={search} />
            <div className="grid content-start gap-5">
              <Card title="Users by version" note="Who is on the latest release"><Donut items={data.versions} /></Card>
              <section id="admin-runs" className="scroll-mt-20">
                <Card title="What stops runs" note="Most common problems, last 7 days">
                  <ul className="space-y-2.5">
                    {data.problems.map((p) => (
                      <li key={p.label} className="flex items-center gap-3">
                        <span className="flex-1">{p.label}</span>
                        <span className="h-2 w-24 rounded-full bg-paper"><span className="grow-in block h-2 rounded-full bg-brick" style={{ width: `${(p.count / topProblem) * 100}%` }} /></span>
                        <strong className="w-8 text-right font-semibold">{p.count}</strong>
                      </li>
                    ))}
                  </ul>
                </Card>
              </section>
            </div>
          </div>

          <div className="grid gap-5 lg:grid-cols-3">
            <section id="admin-activity" className="scroll-mt-20"><Card title="Recent activity"><ActivityList events={data.events} /></Card></section>
            <Card title="Issues and alerts" action={<StatusBadge variant="error" live>{data.issues.length} open</StatusBadge>}>
              <ul className="space-y-3">
                {data.issues.map((issue) => (
                  <li key={issue.title} className="flex items-start gap-3">
                    <StatusBadge variant={LEVEL[issue.level][1]} className="w-[4.75rem] justify-center">{LEVEL[issue.level][0]}</StatusBadge>
                    <div className="min-w-0 flex-1"><p className="leading-snug font-medium">{issue.title}</p><p className="text-sm text-soft">{issue.detail} · {issue.time}</p></div>
                  </li>
                ))}
              </ul>
            </Card>
            <Card title="Admin tools">
              <div className="grid gap-2.5 sm:grid-cols-2 lg:grid-cols-1 2xl:grid-cols-2">
                <ToolTile icon={Megaphone} title="Announcements" note="Message every user" onClick={() => jump("announce")} />
                <ToolTile icon={Rocket} title="Releases" note={`${data.latestRelease.onLatest}% on ${data.latestRelease.version}`} onClick={() => jump("releases")} />
                <ToolTile icon={KeyRound} title="Admins" note="Who can open this page" onClick={() => jump("access")} />
                <ToolTile icon={FileText} title="Export data" note="Users as a CSV file" onClick={() => jump("users")} />
              </div>
            </Card>
          </div>

          <div className="grid gap-5 lg:grid-cols-3">
            <section id="admin-announce" className="scroll-mt-20">
              <Card title="Announcements" note="Shown in every copy of the app when it next starts">
                <TextArea aria-label="Message to all users" rows={3} defaultValue="Version 2.1 sends your daily summary through Gmail. Update from Settings." />
                <Button variant="primary" type="button" leadingIcon={Megaphone} className="mt-3 w-full">Publish message</Button>
              </Card>
            </section>
            <section id="admin-releases" className="scroll-mt-20">
              <Card title="Releases" note="Users hear about a new GitHub release in the app and in their daily email">
                <dl className="grid grid-cols-2 gap-3">
                  <div className="rounded-lg bg-paper p-3"><dt className="text-sm text-soft">Latest on GitHub</dt><dd className="text-xl font-semibold">{data.latestRelease.version}</dd><dd className="text-sm text-soft">{data.latestRelease.published}</dd></div>
                  <div className="rounded-lg bg-paper p-3"><dt className="text-sm text-soft">Users on it</dt><dd className="text-xl font-semibold">{data.latestRelease.onLatest}%</dd><dd className="text-sm text-soft">of active installs</dd></div>
                </dl>
              </Card>
            </section>
            <section id="admin-access" className="scroll-mt-20">
              <Card title="Admins" note="Set in the code, in core/admins.py">
                <p className="text-soft">To add an admin, add their Gmail to <code className="rounded bg-paper px-1">core/admins.py</code> and to the Supabase admins table, then release a new version. This page appears for them once they update and connect that Gmail.</p>
              </Card>
            </section>
          </div>
        </div>
      </div>
    </div>
  );
}

/** Invented numbers for the preview and until Supabase is connected. */
const ACTIVE = [96, 99, 101, 98, 104, 107, 103, 110, 112, 109, 114, 118, 116, 121, 119, 124, 127, 123, 129, 131];
export const ADMIN_SAMPLE: AdminData = {
  kpis: {
    users: { value: 214, previous: 191 },
    active: { value: 131, previous: 118 },
    installs: { value: 23, previous: 19 },
    runs: { value: 842, previous: 767 },
    success: { value: 94.6, previous: 92.1 },
    issues: { value: 7, previous: 9 },
  },
  days: Array.from({ length: 90 }, (_, i) => {
    const d = new Date(2026, 11, 17 - 89 + i);
    return {
      date: d.toLocaleDateString("en-GB", { day: "numeric", month: "short" }),
      installs: [2, 3, 1, 4, 2, 5, 3, 2, 6, 4, 3, 5, 7, 4, 6][i % 15],
      active: Math.round(ACTIVE[i % 20] * (0.6 + (i / 89) * 0.4)),
    };
  }),
  health: [
    { label: "Runs that finish", value: 95 },
    { label: "Summary emails delivered", value: 99 },
    { label: "Naukri sign-in still valid", value: 88 },
    { label: "Gemini quota left", value: 72 },
  ],
  versions: [
    { label: "2.1.0 (latest)", count: 138 },
    { label: "2.0.0", count: 61 },
    { label: "1.9.2", count: 15 },
  ],
  problems: [
    { label: "Gemini limit reached", count: 47 },
    { label: "Naukri session expired", count: 19 },
    { label: "Blocked by Naukri", count: 6 },
    { label: "App crashed", count: 2 },
  ],
  users: [
    { id: "a7f3", name: "Priya Raman", email: "priya@example.com", version: "2.1.0", status: "active", installs: 1, runs7d: 7, applied7d: 168, lastActive: "Today, 6:42 PM" },
    { id: "c21e", name: "Rahul Kumar", email: "rahul@example.com", version: "2.1.0", status: "active", installs: 2, runs7d: 6, applied7d: 141, lastActive: "Today, 9:10 AM" },
    { id: "9b04", name: null, email: null, version: "2.0.0", status: "problem", installs: 1, runs7d: 2, applied7d: 0, lastActive: "Yesterday", problem: "Naukri session expired" },
    { id: "e5d9", name: "Sneha Menon", email: "sneha@example.com", version: "2.1.0", status: "active", installs: 1, runs7d: 5, applied7d: 96, lastActive: "Today, 1:05 PM" },
    { id: "4c2a", name: "Arjun Das", email: "arjun@example.com", version: "2.0.0", status: "active", installs: 1, runs7d: 4, applied7d: 73, lastActive: "Today, 8:30 AM" },
    { id: "1f8c", name: null, email: null, version: "1.9.2", status: "idle", installs: 1, runs7d: 0, applied7d: 0, lastActive: "9 Dec" },
  ],
  events: [
    { time: "Today, 6:42 PM", kind: "run", text: "Priya Raman finished a run: 24 applied" },
    { time: "Today, 4:19 PM", kind: "gmail", text: "A new install connected Gmail" },
    { time: "Today, 4:15 PM", kind: "install", text: "New install on Windows 11, version 2.1.0" },
    { time: "Today, 1:30 PM", kind: "problem", text: "Install 9b04: Naukri session expired" },
    { time: "Today, 11:02 AM", kind: "update", text: "Rahul Kumar updated to 2.1.0" },
  ],
  issues: [
    { level: "high", title: "Naukri blocked 4 installs", detail: "Check whether the site changed", time: "16 Dec" },
    { level: "medium", title: "Gemini limit reached on 47 runs", detail: "Users on the free key", time: "This week" },
    { level: "low", title: "15 users still on 1.9.2", detail: "They see the update notice", time: "This week" },
  ],
  latestRelease: { version: "2.1.0", published: "Released 15 Dec", onLatest: 64 },
};
