import { Bell, Calendar, ChartNoAxesColumn, Crown, House, Layers, PanelLeftClose, PanelLeftOpen, Search, Settings as Gear, X, Zap, type LucideIcon } from "lucide-react";
import { motion } from "motion/react";
import { Component, useEffect, useLayoutEffect, useRef, useState, type ReactNode } from "react";
import { Sidebar as SidebarRoot, SidebarBody, SidebarLink } from "@/components/ui/sidebar";
import { ADMIN_SAMPLE, AdminPage } from "./AdminPage";
import { api, type PageId, type Settings } from "./api";
import { Dashboard } from "./Dashboard";
import { riseIn } from "./motion";
import { Analytics, Applications, Automation, Discover, Interviews } from "./pages";
import { SettingsPage } from "./SettingsPage";
import { SignIn } from "./SignIn";
import { StoreProvider, useCreateStore, useStore } from "./store";
import { UpdateCard, WhatsNewTour } from "./Updates";

const NAV: [PageId, string, LucideIcon][] = [
  ["dashboard", "Dashboard", House],
  ["discover", "Action required", Search],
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
  const signedOut = !store.settings.gmail.address && !store.settings.sign_in_skipped;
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
    <div className="flex h-full flex-col md:flex-row">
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
    <svg aria-hidden className="size-11 shrink-0" viewBox="0 0 48 48" fill="none">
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
  const pinned = settings.sidebar_expanded;
  const [hovered, setHovered] = useState(false);
  const open = pinned || hovered;
  const pin = () => {
    setSettings({ ...settings, sidebar_expanded: !pinned });
    void act(() => api.saveSettings({ sidebar_expanded: !pinned }));
  };
  const link = (id: PageId, label: string, Icon: LucideIcon) => (
    <SidebarLink key={id} link={{ label, active: page === id, onClick: () => go(id), icon: <Icon aria-hidden className="size-5" strokeWidth={1.75} /> }} />
  );
  const PinIcon = pinned ? PanelLeftClose : PanelLeftOpen;
  return (
    <SidebarRoot open={open} setOpen={setHovered} animate={!pinned}>
      <SidebarBody className="justify-between gap-6">
        <div className="flex min-h-0 flex-1 flex-col overflow-x-hidden overflow-y-auto">
          <button type="button" aria-label="Naukri Job Assistant, go to dashboard" title="Go to dashboard" onClick={() => go("dashboard")} className="press mb-5 flex shrink-0 items-center gap-3 rounded-[10px] text-left">
            <Logo />
            {open && (
              <motion.span initial={{ opacity: 0 }} animate={{ opacity: 1 }} className="leading-tight whitespace-pre">
                <span className="block font-semibold">Naukri Job</span>
                <span className="block text-sm text-soft">Assistant</span>
              </motion.span>
            )}
          </button>
          <nav aria-label="Sidebar" className="flex flex-col gap-1">
            {NAV.map(([id, label, icon]) => link(id, label, icon))}
            <hr className="my-2 border-line" />
            {link("settings", "Settings", Gear)}
          </nav>
        </div>
        <div className="flex flex-col gap-1 max-md:hidden">
          <SidebarLink link={{ label: pinned ? "Unpin sidebar" : "Keep open", onClick: pin, icon: <PinIcon aria-hidden className="size-5" strokeWidth={1.75} /> }} />
          <SidebarLink link={{ label: settings.candidate_profile.full_name?.trim() || "Your profile", onClick: () => go("settings"), icon: <Initial /> }} />
        </div>
      </SidebarBody>
    </SidebarRoot>
  );
}

function Initial() {
  const { settings } = useStore();
  const name = settings.candidate_profile.full_name?.trim();
  return <span aria-hidden className="grid size-7 place-items-center rounded-full bg-ink text-sm font-semibold text-white">{(name || "?")[0].toUpperCase()}</span>;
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
        <p className="text-lg leading-tight font-semibold">Naukri Job Assistant</p>
        <p className="text-sm leading-tight text-soft">Searches Naukri and applies for you</p>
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
        <Search aria-hidden className="absolute top-2.5 left-2.5 size-4 text-soft" />
        <input ref={search} type="text" aria-label="Search jobs and companies" aria-keyshortcuts="Control+K" placeholder="Search jobs, companies" className="field pl-8 @md:pr-14" />
        <kbd aria-hidden className="pointer-events-none absolute top-2 right-2 hidden rounded @md:block border border-line px-1 font-sans text-xs leading-4 text-soft">Ctrl K</kbd>
      </form>
      {settings.is_admin && (
        <button type="button" onClick={onAdmin} className="btn shrink-0"><Crown aria-hidden className="size-4 text-marigold" /><span className="max-sm:sr-only">Admin</span></button>
      )}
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
