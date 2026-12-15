import { useLayoutEffect, useRef } from "react";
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

/** Brings in the heading and cards of a page one after another. */
export function riseIn(page: HTMLElement) {
  if (calm()) return;
  page.querySelectorAll(".card, [data-rise]").forEach((element, i) => {
    element.animate(
      { opacity: [0, 1], transform: ["translateY(8px)", "none"], filter: ["blur(4px)", "none"] },
      { duration: 280, delay: 50 * Math.min(i, 7), easing: "cubic-bezier(.23, 1, .32, 1)", fill: "backwards" },
    );
  });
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
