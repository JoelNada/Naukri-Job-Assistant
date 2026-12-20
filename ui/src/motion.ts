import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { flushSync } from "react-dom";

/** True when Windows is set to show fewer animations. */
export const calm = () => matchMedia("(prefers-reduced-motion: reduce)").matches;

/** Fades the old page out while the new one comes in. */
export function changePage(update: () => void) {
  if (calm() || !document.startViewTransition) return update();
  const transition = document.startViewTransition(() => flushSync(update));
  // Rejects when a second click replaces this transition, which is fine.
  transition.ready.catch(() => undefined);
}

/** Brings in the heading and cards of a page one after another, then the first rows of its tables. */
export function riseIn(page: HTMLElement) {
  if (calm()) return;
  const cards = page.querySelectorAll(".card, [data-rise]");
  cards.forEach((element, i) => {
    element.animate(
      { opacity: [0, 1], transform: ["translateY(8px)", "none"], filter: ["blur(4px)", "none"] },
      { duration: 280, delay: 50 * Math.min(i, 7), easing: "cubic-bezier(.23, 1, .32, 1)", fill: "backwards" },
    );
  });
  // Lists read top to bottom, so their rows follow the cards in that order. Rows further down are not waited for.
  page.querySelectorAll("tbody tr").forEach((row, i) => {
    if (i > 11) return;
    row.animate(
      { opacity: [0, 1], transform: ["translateY(4px)", "none"] },
      { duration: 240, delay: 120 + 50 * Math.min(cards.length, 7) + 25 * i, easing: "cubic-bezier(.23, 1, .32, 1)", fill: "backwards" },
    );
  });
}

/** Counts a number up when it first shows, and glides to a new value when it changes. */
export function useCountUp(value: number, duration = 700) {
  const [shown, setShown] = useState(() => (calm() ? value : 0));
  const from = useRef(0);
  useEffect(() => {
    if (calm()) {
      setShown(value);
      from.current = value;
      return;
    }
    const begin = from.current;
    const start = performance.now();
    let frame = 0;
    const tick = (now: number) => {
      const t = Math.min(1, (now - start) / duration);
      setShown(begin + (value - begin) * (1 - (1 - t) ** 3));
      if (t < 1) frame = requestAnimationFrame(tick);
    };
    frame = requestAnimationFrame(tick);
    return () => {
      cancelAnimationFrame(frame);
      from.current = value;
    };
  }, [value, duration]);
  return shown;
}

/** Keeps a highlight behind the current item of a menu. CSS springs it from one item to the next. */
export function useHighlight<T extends HTMLElement>(current: string) {
  const menu = useRef<T>(null);
  const highlight = useRef<HTMLSpanElement>(null);
  useLayoutEffect(() => {
    const place = (animate: boolean) => {
      const item = menu.current!.querySelector<HTMLElement>("[aria-current=page], [aria-selected=true]");
      const style = highlight.current!.style;
      // Nothing to spring from when it was hidden, and following a resize must not lag behind.
      style.transitionProperty = animate && style.opacity === "1" ? "" : "none";
      style.opacity = item?.offsetWidth ? "1" : "0";
      if (!item) return;
      style.translate = `${item.offsetLeft}px ${item.offsetTop}px`;
      style.width = `${item.offsetWidth}px`;
      style.height = `${item.offsetHeight}px`;
    };
    place(true);
    let first = true;
    const observer = new ResizeObserver(() => {
      if (!first) place(false);
      first = false;
    });
    observer.observe(menu.current!);
    return () => observer.disconnect();
  }, [current]);
  return { menu, highlight };
}
