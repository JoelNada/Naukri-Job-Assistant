import { Bell, Calendar, ChartNoAxesColumn, Crown, House, Layers, ListTodo, Search, Settings as Gear, Zap, type LucideIcon } from "lucide-react";
import { Component, useEffect, useLayoutEffect, useRef, useState, type ReactNode } from "react";
import { Avatar } from "@/components/base/avatar/avatar";
import { CloseButton } from "@/components/base/buttons/close-button";
import { Dropdown, DropdownItem, DropdownPopover, DropdownTrigger } from "@/components/base/dropdown/dropdown";
import { Kbd } from "@/components/base/kbd/kbd";
import { ADMIN_SAMPLE, AdminPage } from "./AdminPage";
import { api, type PageId, type Settings } from "./api";
import { Dashboard } from "./Dashboard";
import { riseIn, useHighlight } from "./motion";
import { Analytics, Applications, Automation, Discover, Interviews } from "./pages";
import { SettingsPage } from "./SettingsPage";
import { Button, TextInput } from "./kit";
import { SignIn } from "./SignIn";
import { StoreProvider, useCreateStore, useStore } from "./store";
import { UpdateCard, WhatsNewTour } from "./Updates";

const NAV: [PageId, string, LucideIcon][] = [
  ["dashboard", "Dashboard", House],
  ["discover", "Action required", ListTodo],
  ["applications", "Applications", Layers],
  ["automation", "Automation", Zap],
  ["interviews", "Interviews", Calendar],
  ["analytics", "Analytics", ChartNoAxesColumn],
];
const PAGES: Record<PageId, () => ReactNode> = {
  dashboard: Dashboard,
  discover: Discover,
  applications: Applications,
  automation: Automation,
  interviews: Interviews,
  analytics: Analytics,
  settings: SettingsPage,
};

export function App() {
  const store = useCreateStore();
  if (store === null || typeof store === "string") {
    return <div role="status" className="grid h-full place-items-center text-soft">{store ? `The app could not load: ${store}` : "Opening your workspace"}</div>;
  }
  // A copy built without the creator's Google sign-in (gmail.available false) cannot connect Gmail, so it
  // opens straight on the dashboard instead of offering a button that cannot work.
  const { gmail, sign_in_skipped } = store.settings;
  const signedOut = gmail.available && !gmail.address && !sign_in_skipped;
  return <StoreProvider value={store}>{signedOut ? <SignInGate /> : <Shell />}</StoreProvider>;
}

/** Until the user signs in with Google (or chooses not to), the app opens on the sign-in screen. */
function SignInGate() {
  const { setSettings } = useStore();
  const [waiting, setWaiting] = useState(false);
  const [error, setError] = useState("");
  const attempt = async (action: () => Promise<Settings>) => {
    setError("");
    try {
      setSettings(await action());
    } catch (failure) {
      setError((failure as Error).message);
    }
  };
  const google = async () => {
    setWaiting(true);
    await attempt(api.connectGmail);
    setWaiting(false);
  };
  return <SignIn waiting={waiting} error={error} onGoogle={() => void google()} onSkip={() => void attempt(() => api.saveSettings({ sign_in_skipped: true }))} />;
}

/** Keeps the sidebar, and any run in progress, reachable if one page breaks. */
class PageBoundary extends Component<{ children: ReactNode }> {
  state = { failed: false };
  static getDerivedStateFromError = () => ({ failed: true });
  render() {
    if (!this.state.failed) return this.props.children;
    return <p role="alert" className="card p-5">This page could not be shown. Open another page, or restart the app. Your data is safe.</p>;
  }
}

function Shell() {
  const { page, toast, dismissToast, settings } = useStore();
  const [admin, setAdmin] = useState(false);
  const Page = PAGES[page];
  const main = useRef<HTMLElement>(null);
  useLayoutEffect(() => {
    // Braces matter: newer browsers return a promise here, which React would treat as a cleanup function.
    void main.current?.scrollTo(0, 0);
    riseIn(main.current!);
  }, [page]);
  if (admin && settings.is_admin) {
    // Only the app's builders (core/admins.py) get here. Sample numbers until Supabase is connected.
    return <div className="h-full overflow-y-auto"><AdminPage data={ADMIN_SAMPLE} sample adminName={settings.gmail.name || "Admin"} onExit={() => setAdmin(false)} /></div>;
  }
  return (
    <div className="flex h-full">
      <a href="#page" onClick={(event) => { event.preventDefault(); main.current!.focus(); }} className="btn btn-primary fixed top-3 left-3 z-20 not-focus:sr-only">Skip to page</a>
      <Sidebar />
      <div className="flex min-w-0 flex-1 flex-col">
        <TopBar onAdmin={() => setAdmin(true)} />
        <main ref={main} id="page" tabIndex={-1} className="min-h-0 flex-1 overflow-y-auto px-3 py-5 outline-none [scrollbar-gutter:stable] sm:px-6 [view-transition-name:page]">
          <div className="@container mx-auto max-w-[1560px]"><PageBoundary key={page}><Page /></PageBoundary></div>
        </main>
      </div>
      <div aria-live="polite" className="on-dark fixed bottom-5 left-1/2 z-10 w-max max-w-[calc(100vw-1.5rem)] -translate-x-1/2">
        {toast && (
          <div key={toast.text} role={toast.error ? "alert" : undefined} className={`pop-in flex max-w-xl items-center gap-3 rounded-md px-4 py-2.5 text-white shadow-lg ${toast.error ? "bg-brick" : "bg-ink"}`}>
            <span>{toast.text}</span>
            <CloseButton size="sm" aria-label="Dismiss" onClick={dismissToast} className="on-dark -m-1 text-white hover:bg-white/15 hover:text-white" />
          </div>
        )}
      </div>
      <UpdateCard />
      <WhatsNewTour />
    </div>
  );
}

/** The same drawing as assets/logo.svg, which the Windows icon is made from. */
function Logo() {
  return (
    <svg aria-hidden className="size-11" viewBox="0 0 48 48" fill="none">
      <rect width="48" height="48" rx="11" fill="#0a4639" />
      <path d="M17 16v-2.5a3.5 3.5 0 0 1 3.5-3.5h5a3.5 3.5 0 0 1 3.5 3.5V16" stroke="#f2b134" strokeWidth="3.5" />
      <rect x="7" y="15.5" width="32" height="23" rx="5" fill="#f2b134" />
      <path d="m15.5 26 7.5 7.5L41.5 14" stroke="#0a4639" strokeWidth="10" strokeLinejoin="round" strokeLinecap="round" />
      <path d="m15.5 26 7.5 7.5L41.5 14" stroke="#fff" strokeWidth="4.5" strokeLinejoin="round" strokeLinecap="round" />
    </svg>
  );
}

/**
 * Narrow by default; it opens over the page while the pointer rests on it or a key moves focus into it,
 * so there is no button to open or close it.
 */
function Sidebar() {
  const { page, go } = useStore();
  const [open, setOpen] = useState(false);
  // After a pick the panel stays shut until the pointer really moves. Opening on movement, not on
  // entering, matters: the browser re-sends leave and enter when the page changes under a still pointer.
  const pickedAt = useRef<{ x: number; y: number } | null>(null);
  const { menu, highlight } = useHighlight<HTMLElement>(page);
  const row = "relative flex h-11 w-full shrink-0 items-center gap-3 rounded-lg px-3 font-medium whitespace-nowrap";
  const fade = `transition-opacity duration-150 ${open ? "" : "opacity-0"}`;
  const item = (id: PageId, label: string, Icon: LucideIcon) => (
    <button
      key={id}
      type="button"
      aria-label={label}
      aria-current={page === id ? "page" : undefined}
      // Picking a page closes the panel, so it never covers the page just opened.
      onClick={(event) => { go(id); pickedAt.current = { x: event.clientX, y: event.clientY }; setOpen(false); }}
      className={`${row} ${page === id ? "text-white" : "text-soft hover:bg-paper hover:text-ink"}`}
    >
      <Icon aria-hidden className="size-5 shrink-0" strokeWidth={1.75} /><span className={fade}>{label}</span>
    </button>
  );
  return (
    // The placeholder keeps the page where it is; the panel itself widens over it.
    <div className="relative z-30 w-14 shrink-0 sm:w-[4.25rem]">
      <aside
        onPointerMove={(event) => {
          const at = pickedAt.current;
          if (at && Math.hypot(event.clientX - at.x, event.clientY - at.y) < 8) return;
          pickedAt.current = null;
          if (!open) setOpen(true);
        }}
        onPointerLeave={() => setOpen(false)}
        // Only keyboard focus opens it: a mouse click leaves focus on the button, which would hold it open.
        onFocus={(event) => { if (event.target.matches(":focus-visible")) setOpen(true); }}
        onBlur={(event) => { if (!event.currentTarget.contains(event.relatedTarget)) setOpen(false); }}
        className={`absolute inset-y-0 left-0 flex flex-col gap-1.5 overflow-x-hidden overflow-y-auto border-r border-line bg-surface p-1.5 transition-[width,box-shadow] duration-250 ease-natural sm:p-3 ${open ? "w-56 shadow-xl" : "w-14 sm:w-[4.25rem]"}`}
      >
        <button type="button" aria-label="Naukri Job Assistant, go to dashboard" title="Go to dashboard" onClick={() => go("dashboard")} className="press mb-3 size-11 shrink-0 rounded-[10px]">
          <Logo />
        </button>
        <nav ref={menu} aria-label="Sidebar" className="relative flex flex-col gap-1.5">
          <span ref={highlight} aria-hidden className="highlight rounded-lg bg-brand" />
          {NAV.map(([id, label, icon]) => item(id, label, icon))}
          <hr className="my-2 border-line" />
          {item("settings", "Settings", Gear)}
        </nav>
      </aside>
    </div>
  );
}

function TopBar({ onAdmin }: { onAdmin: () => void }) {
  const { go, settings, showApplications } = useStore();
  const search = useRef<HTMLInputElement>(null);
  useEffect(() => {
    const focus = (event: KeyboardEvent) => {
      if (event.ctrlKey && event.key.toLowerCase() === "k") {
        event.preventDefault();
        search.current?.focus();
      }
    };
    window.addEventListener("keydown", focus);
    return () => window.removeEventListener("keydown", focus);
  }, []);
  const name = settings.candidate_profile.full_name?.trim();
  return (
    <header className="@container shrink-0 border-b border-line bg-surface">
      <div className="flex h-[4.25rem] items-center gap-2 px-3 sm:gap-4 sm:px-6">
      <div className="hidden shrink-0 @xl:block">
        <p className="text-lg leading-tight font-semibold">Job Assistant</p>
        <p className="text-sm leading-tight text-soft">Searches your job portals and applies for you</p>
      </div>
      <form
        role="search"
        onSubmit={(event) => {
          event.preventDefault();
          // The search covers every job found, not only applications.
          showApplications({ search: search.current!.value, stage: "everything" });
        }}
        className="relative ml-auto max-w-80 min-w-0 flex-1"
      >
        <TextInput ref={search} type="text" aria-label="Search jobs and companies" aria-keyshortcuts="Control+K" placeholder="Search jobs, companies" leadingIcon={Search} fieldClassName="@md:pr-14" />
        <Kbd aria-hidden className="pointer-events-none absolute top-2 right-2 hidden @md:inline-flex">Ctrl K</Kbd>
      </form>
      {settings.is_admin && (
        <Button variant="secondary" leadingIcon={Crown} onClick={onAdmin} className="shrink-0">Admin</Button>
      )}
      <Notices />
      <button type="button" aria-label="Your profile" title={name || "Your profile"} onClick={() => go("settings")} className="press shrink-0 rounded-full">
        <Avatar aria-hidden size="lg" initials={(name || "?")[0].toUpperCase()} className="bg-ink text-white" />
      </button>
      </div>
    </header>
  );
}

/** The bell and what needs attention (BoardUI Dropdown). */
function Notices() {
  const { data, status, go, act } = useStore();
  const [open, setOpen] = useState(false);
  const count = data.notices.length + (status.update ? 1 : 0);
  const run = (action: () => void) => () => {
    setOpen(false);
    action();
  };
  return (
    <Dropdown isOpen={open} onOpenChange={setOpen}>
      <DropdownTrigger aria-label={count ? `Notifications, ${count} need attention` : "Notifications"} className="relative shrink-0 rounded-md p-1.5 hover:bg-paper">
        <Bell aria-hidden className="size-5" strokeWidth={1.75} />
        {count > 0 && <span aria-hidden className="absolute top-1 right-1 size-2.5 rounded-full border-2 border-surface bg-brick" />}
      </DropdownTrigger>
      <DropdownPopover aria-label="Needs your attention" placement="bottom end" className="w-80 max-w-[calc(100vw-1.5rem)] text-ink">
        <p className="px-2 pt-1 pb-1 text-base font-semibold">Needs your attention</p>
        {status.update && <DropdownItem onSelect={run(() => void act(api.openUpdate))}>Version {status.update.version} is available. Download it.</DropdownItem>}
        {count ? (
          data.notices.map((notice) => <DropdownItem key={notice.text} onSelect={run(() => go(notice.page))}>{notice.text}</DropdownItem>)
        ) : (
          <p className="px-2 pb-2 text-soft">Nothing right now.</p>
        )}
      </DropdownPopover>
    </Dropdown>
  );
}
