import { Bell, Calendar, ChartNoAxesColumn, House, Layers, PanelLeftClose, PanelLeftOpen, Search, Settings as Gear, X, Zap, type LucideIcon } from "lucide-react";
import { Component, useEffect, useLayoutEffect, useRef, type ReactNode } from "react";
import { api, type PageId } from "./api";
import { Dashboard } from "./Dashboard";
import { riseIn, useHighlight } from "./motion";
import { Analytics, Applications, Automation, Discover, Interviews } from "./pages";
import { SettingsPage } from "./SettingsPage";
import { StoreProvider, useCreateStore, useStore } from "./store";
import { UpdateCard, WhatsNewTour } from "./Updates";

const NAV: [PageId, string, LucideIcon][] = [
  ["dashboard", "Dashboard", House],
  ["discover", "Discover Jobs", Search],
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
  return <StoreProvider value={store}><Shell /></StoreProvider>;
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
  const { page, toast, dismissToast } = useStore();
  const Page = PAGES[page];
  const main = useRef<HTMLElement>(null);
  useLayoutEffect(() => {
    // Braces matter: newer browsers return a promise here, which React would treat as a cleanup function.
    void main.current?.scrollTo(0, 0);
    riseIn(main.current!);
  }, [page]);
  return (
    <div className="flex h-full">
      <a href="#page" onClick={(event) => { event.preventDefault(); main.current!.focus(); }} className="btn btn-primary fixed top-3 left-3 z-20 not-focus:sr-only">Skip to page</a>
      <Sidebar />
      <div className="flex min-w-0 flex-1 flex-col">
        <TopBar />
        <main ref={main} id="page" tabIndex={-1} className="min-h-0 flex-1 overflow-y-auto px-3 py-5 outline-none [scrollbar-gutter:stable] sm:px-6 [view-transition-name:page]">
          <div className="@container mx-auto max-w-[1560px]"><PageBoundary key={page}><Page /></PageBoundary></div>
        </main>
      </div>
      <div aria-live="polite" className="on-dark fixed bottom-5 left-1/2 z-10 w-max max-w-[calc(100vw-1.5rem)] -translate-x-1/2">
        {toast && (
          <div key={toast.text} role={toast.error ? "alert" : undefined} className={`pop-in flex max-w-xl items-center gap-3 rounded-md px-4 py-2.5 text-white shadow-lg ${toast.error ? "bg-brick" : "bg-ink"}`}>
            <span>{toast.text}</span>
            <button type="button" aria-label="Dismiss" onClick={dismissToast} className="on-dark -m-1 rounded p-1"><X aria-hidden className="size-4" /></button>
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

function Sidebar() {
  const { page, go, settings, setSettings, act } = useStore();
  const open = settings.sidebar_expanded;
  const { menu, highlight } = useHighlight<HTMLElement>(page);
  const toggle = () => {
    setSettings({ ...settings, sidebar_expanded: !open });
    void act(() => api.saveSettings({ sidebar_expanded: !open }));
  };
  const row = "relative flex h-11 w-full shrink-0 items-center gap-3 rounded-lg px-3 font-medium whitespace-nowrap";
  const fade = `transition-opacity duration-150 ${open ? "" : "opacity-0"}`;
  const item = (id: PageId, label: string, Icon: LucideIcon) => (
    <button
      key={id}
      type="button"
      aria-label={label}
      title={open ? undefined : label}
      aria-current={page === id ? "page" : undefined}
      onClick={() => go(id)}
      className={`${row} ${page === id ? "text-white" : "text-soft hover:bg-paper hover:text-ink"}`}
    >
      <Icon aria-hidden className="size-5 shrink-0" strokeWidth={1.75} /><span className={fade}>{label}</span>
    </button>
  );
  const ToggleIcon = open ? PanelLeftClose : PanelLeftOpen;
  return (
    <aside className={`flex shrink-0 flex-col gap-1.5 overflow-x-hidden overflow-y-auto border-r border-line bg-surface p-1.5 transition-[width] duration-250 ease-natural sm:p-3 ${open ? "w-14 sm:w-56" : "w-14 sm:w-[4.25rem]"}`}>
      <button type="button" aria-label="Naukri Job Assistant, go to dashboard" title="Go to dashboard" onClick={() => go("dashboard")} className="press mb-3 size-11 shrink-0 rounded-[10px]">
        <Logo />
      </button>
      <nav ref={menu} aria-label="Sidebar" className="relative flex flex-col gap-1.5">
        <span ref={highlight} aria-hidden className="highlight rounded-lg bg-brand" />
        {NAV.map(([id, label, icon]) => item(id, label, icon))}
        <hr className="my-2 border-line" />
        {item("settings", "Settings", Gear)}
      </nav>
      <button
        type="button"
        aria-expanded={open}
        aria-label={open ? "Collapse sidebar" : "Expand sidebar"}
        title={open ? undefined : "Expand sidebar"}
        onClick={toggle}
        className={`${row} mt-auto text-soft hover:bg-paper hover:text-ink max-sm:hidden`}
      >
        <ToggleIcon aria-hidden className="size-5 shrink-0" strokeWidth={1.75} /><span className={fade}>Collapse</span>
      </button>
    </aside>
  );
}

function TopBar() {
  const { page, go, settings, showApplications } = useStore();
  const search = useRef<HTMLInputElement>(null);
  const { menu, highlight } = useHighlight<HTMLElement>(page);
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
        <p className="text-lg leading-tight font-semibold">Naukri Job Assistant</p>
        <p className="text-sm leading-tight text-soft">Job search & application CRM</p>
      </div>
      {/* With too little room the sidebar, which has the same pages, takes over. */}
      <nav ref={menu} aria-label="Main" className="relative hidden min-w-0 flex-1 justify-center gap-1 @min-[1090px]:flex">
        <span ref={highlight} aria-hidden className="highlight rounded-md bg-brand" />
        {NAV.map(([id, label, Icon]) => (
          <button
            key={id}
            type="button"
            aria-current={page === id ? "page" : undefined}
            onClick={() => go(id)}
            className={`relative flex h-9 items-center gap-2 rounded-md px-2.5 font-medium whitespace-nowrap transition-colors duration-150 ${page === id ? "text-white" : "hover:bg-paper"}`}
          >
            <Icon aria-hidden className="hidden size-[1.1rem] @min-[1400px]:block" strokeWidth={1.75} />{label}
          </button>
        ))}
      </nav>
      <form
        role="search"
        onSubmit={(event) => {
          event.preventDefault();
          // The search covers every job found, not only applications.
          showApplications({ search: search.current!.value, stage: "everything" });
        }}
        className="relative ml-auto max-w-60 min-w-0 flex-1 @[1090px]:shrink-0 @[1090px]:basis-60 @[1090px]:grow-0"
      >
        <Search aria-hidden className="absolute top-2.5 left-2.5 size-4 text-soft" />
        <input ref={search} type="text" aria-label="Search jobs and companies" aria-keyshortcuts="Control+K" placeholder="Search jobs, companies" className="field pl-8 @md:pr-14" />
        <kbd aria-hidden className="pointer-events-none absolute top-2 right-2 hidden rounded @md:block border border-line px-1 font-sans text-xs leading-4 text-soft">Ctrl K</kbd>
      </form>
      <Notices />
      <button type="button" aria-label="Your profile" title={name || "Your profile"} onClick={() => go("settings")} className="grid size-9 shrink-0 place-items-center rounded-full bg-ink font-semibold text-white">
        <span aria-hidden>{(name || "?")[0].toUpperCase()}</span>
      </button>
      </div>
    </header>
  );
}

function Notices() {
  const { data, status, go, act } = useStore();
  const panel = useRef<HTMLDivElement>(null);
  const count = data.notices.length + (status.update ? 1 : 0);
  return (
    <>
      <button type="button" popoverTarget="notices" aria-label={count ? `Notifications, ${count} need attention` : "Notifications"} className="relative shrink-0 rounded-md p-1.5 hover:bg-paper">
        <Bell aria-hidden className="size-5" strokeWidth={1.75} />
        {count > 0 && <span aria-hidden className="absolute top-1 right-1 size-2.5 rounded-full border-2 border-surface bg-brick" />}
      </button>
      <div ref={panel} id="notices" popover="auto" className="menu origin-top-right fixed inset-auto top-16 right-3 m-0 w-80 max-w-[calc(100vw-1.5rem)] sm:right-5 rounded-lg border border-line bg-surface p-2 text-ink shadow-lg">
        <p className="px-2 pt-1 pb-2 text-base font-semibold">Needs your attention</p>
        {status.update && (
          <button type="button" onClick={() => { panel.current!.hidePopover(); void act(api.openUpdate); }} className="block w-full rounded p-2 text-left hover:bg-paper">Version {status.update.version} is available. Download it.</button>
        )}
        {count ? (
          data.notices.map((notice) => (
            <button key={notice.text} type="button" onClick={() => { panel.current!.hidePopover(); go(notice.page); }} className="block w-full rounded p-2 text-left hover:bg-paper">{notice.text}</button>
          ))
        ) : (
          <p className="px-2 pb-2 text-soft">Nothing right now.</p>
        )}
      </div>
    </>
  );
}
