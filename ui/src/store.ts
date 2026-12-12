import { createContext, useCallback, useContext, useEffect, useRef, useState } from "react";
import { api, ApiError, type AppInfo, type Data, type PageId, type Settings, type Stage, type Status } from "./api";
import { changePage } from "./motion";

export interface JobFilter {
  search: string;
  stage: Stage | "all" | "everything";
}
export interface Store {
  status: Status;
  data: Data;
  settings: Settings;
  setSettings: (settings: Settings) => void;
  info: AppInfo;
  /** While set, the what's new tour is open and covers releases after this version. */
  tourSince: string | null;
  startTour: () => void;
  endTour: () => void;
  page: PageId;
  go: (page: PageId) => void;
  filter: JobFilter;
  showApplications: (filter: Partial<JobFilter>) => void;
  refresh: () => Promise<void>;
  /** Runs an action, shows its error or success message, and reports whether it worked. */
  act: <T>(action: () => Promise<T>, done?: string | ((result: T) => string | null)) => Promise<boolean>;
  toast: { text: string; error: boolean } | null;
  dismissToast: () => void;
  /** Set by the Search & limits form while it has unsaved edits, so starting a run can save them first. */
  saveSearch: React.RefObject<(() => Promise<boolean>) | null>;
}

const Context = createContext<Store | null>(null);
export const StoreProvider = Context.Provider;
export const useStore = () => useContext(Context)!;

export function useCreateStore(): Store | string | null {
  const [status, setStatus] = useState<Status | null>(null);
  const [data, setData] = useState<Data | null>(null);
  const [settings, setSettings] = useState<Settings | null>(null);
  const [fatal, setFatal] = useState("");
  const [page, setPage] = useState<PageId>("dashboard");
  const [info, setInfo] = useState<AppInfo | null>(null);
  const [tourSince, setTourSince] = useState<string | null>(null);
  const [filter, setFilter] = useState<JobFilter>({ search: "", stage: "all" });
  const [toast, setToast] = useState<Store["toast"]>(null);
  const saveSearch = useRef<(() => Promise<boolean>) | null>(null);
  const revision = useRef(-1);

  const refresh = useCallback(async () => {
    const next = await api.status();
    if (next.revision !== revision.current) {
      const fresh = await api.data();
      revision.current = fresh.revision;
      setData(fresh);
    }
    setStatus(next);
  }, []);

  useEffect(() => {
    let stopped = false;
    let timer = 0;
    const poll = async () => {
      try {
        await refresh();
      } catch (error) {
        // Before the first answer there is nothing to show; afterwards, keep the last good state.
        setFatal(String((error as Error).message));
      }
      if (!stopped) timer = window.setTimeout(poll, 1000);
    };
    api.settings().then(setSettings, (error: Error) => setFatal(error.message));
    api.appInfo().then(
      (next) => {
        setInfo(next);
        setTourSince(next.upgradedFrom);
      },
      (error: Error) => setFatal(error.message),
    );
    void poll();
    return () => {
      stopped = true;
      window.clearTimeout(timer);
    };
  }, [refresh]);

  useEffect(() => {
    if (!toast || toast.error) return;
    const timer = window.setTimeout(() => setToast(null), 4000);
    return () => window.clearTimeout(timer);
  }, [toast]);

  const act = useCallback<Store["act"]>(
    async (action, done) => {
      try {
        const result = await action();
        const text = typeof done === "function" ? done(result) : done;
        setToast(text ? { text, error: false } : null);
        await refresh();
        return true;
      } catch (error) {
        setToast({ text: error instanceof ApiError ? error.message : "Something went wrong. Try again.", error: true });
        return false;
      }
    },
    [refresh],
  );

  const go = useCallback((next: PageId) => (next === page ? undefined : changePage(() => setPage(next))), [page]);
  const showApplications = useCallback(
    (next: Partial<JobFilter>) => {
      setFilter({ search: "", stage: "all", ...next });
      go("applications");
    },
    [go],
  );
  const endTour = () => {
    setTourSince(null);
    go("dashboard");
    void act(api.markVersionSeen);
  };

  if (!status || !data || !settings || !info) return fatal || null;
  return {
    status, data, settings, setSettings, info, tourSince, startTour: () => setTourSince(info.version), endTour, page, go, filter, showApplications, refresh, act, toast,
    dismissToast: () => setToast(null), saveSearch,
  };
}
