import { Download, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { api } from "./api";
import { useStore } from "./store";
import { RELEASES, releasesSince } from "./whatsNew";

/** Offers a newer release. It never interrupts: the rest of the app stays usable. */
export function UpdateCard() {
  const { status, act, tourSince, info } = useStore();
  const [later, setLater] = useState("");
  const update = status.update;
  const progress = status.updateProgress;
  const busy = progress?.state === "downloading" || progress?.state === "verifying" || progress?.state === "installing";
  if (!update || update.version === later || tourSince) return null;
  const canInstall = Boolean(update.canInstall);
  return (
    <section aria-label="Update available" role="status" className="pop-in fixed right-3 bottom-5 z-10 w-88 max-w-[calc(100vw-1.5rem)] sm:right-5 rounded-xl border border-line bg-surface p-4 shadow-xl">
      <div className="flex items-start gap-3">
        <Download aria-hidden className="mt-0.5 size-5 shrink-0 text-brand" strokeWidth={1.75} />
        <h2 className="flex-1 text-lg leading-tight font-semibold">Version {update.version} is ready</h2>
        <button type="button" aria-label="Close update notice" disabled={busy} onClick={() => setLater(update.version)} className="-m-1 rounded p-1 text-soft hover:text-ink disabled:opacity-40"><X aria-hidden className="size-4" /></button>
      </div>
      {update.notes.length > 0 && <ul className="mt-2 list-disc space-y-1 pl-12 marker:text-soft">{update.notes.map((note, i) => <li key={i} className="break-words">{note}</li>)}</ul>}
      <p className="mt-2 pl-8 text-soft">
        {canInstall
          ? info.windows
            ? "Downloads, verifies, installs, and restarts automatically. Your settings and job history stay."
            : "Downloads and verifies the Linux package for this computer. Your settings and job history stay."
          : `The download opens in your browser. ${info.windows ? "Run the file to update." : "Install it the same way as the first time."} Your settings and job history stay.`}
      </p>
      {progress && progress.state !== "idle" && (
        <div className="mt-2.5 pl-8">
          <div className="h-2 overflow-hidden rounded-sm bg-paper">
            <div
              className={`h-2 rounded-sm transition-[width] duration-300 ${progress.state === "error" ? "bg-brick" : "bg-brand"}`}
              style={{ width: `${progress.state === "error" ? 100 : Math.max(5, progress.percent)}%` }}
            />
          </div>
          {progress.message && <p className={`mt-1 text-sm break-words ${progress.state === "error" ? "text-brick" : "text-soft"}`}>{progress.message}</p>}
        </div>
      )}
      <div className="mt-3 flex flex-wrap items-center justify-end gap-2">
        {canInstall && (
          <button type="button" className="mr-auto text-sm text-soft underline underline-offset-2 hover:text-ink" onClick={() => void act(api.openUpdate)}>
            Browser
          </button>
        )}
        <button type="button" className="btn" disabled={busy} onClick={() => setLater(update.version)}>Later</button>
        {canInstall ? (
          <button
            type="button"
            className="btn btn-primary"
            disabled={busy}
            onClick={() => void act(api.installUpdate)}
          >
            {busy ? "Updating..." : progress?.state === "error" ? "Retry update" : "Update now"}
          </button>
        ) : (
          <button type="button" className="btn btn-primary" onClick={() => void act(api.openUpdate).then((worked) => worked && setLater(update.version))}>
            Download update
          </button>
        )}
      </div>
    </section>
  );
}

const GAP = 14;

/** Walks through what changed, pointing at each thing on its real page. */
export function WhatsNewTour() {
  const { tourSince, endTour, go } = useStore();
  if (!tourSince) return null;
  const releases = releasesSince(tourSince);
  return <Tour releases={releases.length ? releases : RELEASES.slice(0, 1)} go={go} onEnd={endTour} />;
}

interface TourProps {
  releases: typeof RELEASES;
  go: ReturnType<typeof useStore>["go"];
  onEnd: () => void;
}
function Tour({ releases, go, onEnd }: TourProps) {
  const steps = releases.flatMap((release) => release.steps);
  const [at, setAt] = useState(-1); // -1 is the welcome
  const step = at < 0 ? undefined : steps[at];
  const dialog = useRef<HTMLDialogElement>(null);
  const light = useRef<HTMLDivElement>(null);
  const card = useRef<HTMLDivElement>(null);
  const next = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    if (!dialog.current!.open) dialog.current!.showModal();
    next.current!.focus();
  }, []);

  // Follow the target every frame, because pages animate in and the window can be resized.
  useEffect(() => {
    let frame = 0;
    let found = false;
    let last = "";
    const follow = () => {
      frame = requestAnimationFrame(follow);
      const target = step && document.querySelector(`[data-tour="${step.target}"]`);
      if (target && !found) {
        found = true;
        // Not scrollIntoView, which also moves the window's fixed frame.
        const main = target.closest("main")!;
        const [area, box] = [main.getBoundingClientRect(), target.getBoundingClientRect()];
        main.scrollTop += box.top + box.height / 2 - (area.top + area.height / 2);
      }
      const box = target?.getBoundingClientRect() ?? new DOMRect(innerWidth / 2, innerHeight / 2, 0, 0);
      const { offsetWidth: width, offsetHeight: height } = card.current!;
      const key = [box.x, box.y, box.width, box.height, width, height, innerWidth, innerHeight].map(Math.round).join();
      if (key === last) return;
      last = key;

      const pad = target ? 6 : 0;
      Object.assign(light.current!.style, {
        translate: `${box.x - pad}px ${box.y - pad}px`,
        width: `${box.width + 2 * pad}px`,
        height: `${box.height + 2 * pad}px`,
      });
      const space = width + 2 * GAP;
      let x = box.x + box.width / 2 - width / 2;
      let y = box.y + box.height / 2 - height / 2;
      if (target) {
        if (box.left > space) x = box.left - width - GAP;
        else if (innerWidth - box.right > space) x = box.right + GAP;
        else y = box.top > height + 2 * GAP ? box.top - height - GAP : box.bottom + GAP;
      }
      x = Math.max(GAP, Math.min(x, innerWidth - width - GAP));
      y = Math.max(GAP, Math.min(y, innerHeight - height - GAP));
      card.current!.style.translate = `${x}px ${y}px`;
    };
    follow();
    return () => cancelAnimationFrame(frame);
  }, [step]);

  const show = (index: number) => {
    if (index >= steps.length) return dialog.current!.close();
    if (index >= 0) go(steps[index].page);
    setAt(index);
  };
  return (
    <dialog ref={dialog} aria-labelledby="tour-title" aria-describedby="tour-text" onClose={onEnd} className="tour fixed inset-0 m-0 size-full max-h-none max-w-none overflow-hidden bg-transparent text-ink">
      <div ref={light} aria-hidden className="tour-light absolute top-0 left-0 rounded-2xl" />
      <div ref={card} className="tour-card absolute top-0 left-0 w-92 max-w-[calc(100vw-1.75rem)] rounded-xl bg-surface p-5 shadow-xl">
        {/* The key makes the text come in again for every step. */}
        <div key={at} aria-live="polite" className="rise-in">
          {step ? (
            <>
              <h2 id="tour-title" className="text-xl leading-tight font-semibold">{step.title}</h2>
              <div id="tour-text" className="mt-2 space-y-2">
                {step.before && <p className="text-soft"><strong className="font-semibold">Before:</strong> {step.before}</p>}
                <p><strong className="font-semibold">{step.before ? "Now:" : "New:"}</strong> {step.now}</p>
              </div>
            </>
          ) : (
            <>
              <h2 id="tour-title" className="text-xl leading-tight font-semibold">What's new in version {releases[0].version}</h2>
              <div id="tour-text" className="mt-2 space-y-2">{releases.map((release) => <p key={release.version}>{release.summary}</p>)}</div>
            </>
          )}
        </div>
        <div className="mt-5 flex items-center gap-2.5">
          <span className="flex-1 text-soft">{step && `${at + 1} of ${steps.length}`}</span>
          {at < steps.length - 1 && <button type="button" className="btn border-transparent" onClick={() => dialog.current!.close()}>Skip</button>}
          {at > 0 && <button type="button" className="btn" onClick={() => show(at - 1)}>Back</button>}
          <button ref={next} type="button" className="btn btn-primary" onClick={() => show(at + 1)}>{at < 0 ? "Show me" : at < steps.length - 1 ? "Next" : "Done"}</button>
        </div>
      </div>
    </dialog>
  );
}
