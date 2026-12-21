"use client";

/**
 * The animated dropdown from 21st.dev, fitted to this app:
 * - the app's colours (ink, line, paper, brand) instead of stone, and no dark theme, which the app does not have;
 * - the trigger can show the chosen option (`display="value"`), as every dropdown in the app does;
 * - the menu opens in a layer over the page, so a table, card or dialog cannot cut it off;
 * - section headings (`heading: true`), a small size, and the label wiring a form field needs.
 * Keyboard use, typeahead and the motion are the original's.
 */
import { useCallback, useEffect, useId, useLayoutEffect, useRef, useState, type CSSProperties } from "react";
import { createPortal } from "react-dom";
import { AnimatePresence, motion, useReducedMotion } from "motion/react";
import { cx } from "@/utils/cx";

const EASE = [0.23, 1, 0.32, 1] as const;

const EXIT = [0.4, 0, 1, 1] as const;
const CELL = {
  type: "spring",
  stiffness: 520,
  damping: 34,
  mass: 0.45,
} as const;

const NUDGE = {
  type: "spring",
  stiffness: 700,
  damping: 46,
  mass: 0.5,
} as const;
const NONE = { duration: 0 } as const;

const SLIDE = {
  type: "spring",
  stiffness: 700,
  damping: 46,
  mass: 0.5,
} as const;

const ROW_H = 32;
const MENU_MAX_H = 216 + 12;

const OPEN = {
  type: "spring",
  stiffness: 620,
  damping: 38,
  mass: 0.6,
} as const;

export type DropdownItem = {
  value: string;
  label: string;
  hint?: string;
  disabled?: boolean;
  /** A section title: shown, never chosen. */
  heading?: boolean;
};

export type UseDropdownOptions = {
  items: DropdownItem[];
  value?: string;
  defaultValue?: string;
  onChange?: (value: string) => void;
  disabled?: boolean;
  typeaheadDelay?: number;
  defaultOpen?: boolean;
};

const unusable = (item: DropdownItem | undefined) => !item || item.disabled || item.heading;

export function useDropdown({
  items,
  value,
  defaultValue,
  onChange,
  disabled = false,
  typeaheadDelay = 600,
  defaultOpen = false,
}: UseDropdownOptions) {
  const uid = useId();
  const listId = `${uid}-list`;
  const itemId = useCallback((i: number) => `${uid}-opt-${i}`, [uid]);

  const [uncontrolled, setUncontrolled] = useState<string | null>(
    defaultValue ?? null,
  );
  const selectedValue = value !== undefined ? value : uncontrolled;
  const selectedIndex = items.findIndex((it) => !it.heading && it.value === selectedValue);

  const [open, setOpen] = useState(defaultOpen);
  const [activeIndex, setActiveIndex] = useState(-1);

  const rootRef = useRef<HTMLDivElement>(null);
  const menuRef = useRef<HTMLDivElement>(null);
  const triggerRef = useRef<HTMLButtonElement>(null);
  const listRef = useRef<HTMLUListElement>(null);
  const itemRefs = useRef<(HTMLLIElement | null)[]>([]);
  const viaKey = useRef(false);
  const buffer = useRef("");
  const bufferTimer = useRef<ReturnType<typeof setTimeout> | null>(null);

  const emit = useRef(onChange);
  emit.current = onChange;

  const step = useCallback(
    (from: number, dir: 1 | -1) => {
      const n = items.length;
      if (n === 0) return -1;
      let i = from;
      for (let k = 0; k < n; k++) {
        i = (i + dir + n) % n;
        if (!unusable(items[i])) return i;
      }
      return from;
    },
    [items],
  );

  const edge = useCallback(
    (dir: 1 | -1) => step(dir === 1 ? -1 : items.length, dir),
    [step, items.length],
  );

  const openMenu = useCallback(
    (index?: number) => {
      if (disabled || items.length === 0) return;
      const usable = selectedIndex >= 0 && !unusable(items[selectedIndex]);
      viaKey.current = true;
      setActiveIndex(index ?? (usable ? selectedIndex : edge(1)));
      setOpen(true);
    },
    [disabled, items, selectedIndex, edge],
  );

  const close = useCallback((restoreFocus = true) => {
    buffer.current = "";
    setOpen(false);
    setActiveIndex(-1);
    if (restoreFocus) triggerRef.current?.focus();
  }, []);

  const select = useCallback(
    (index: number) => {
      const item = items[index];
      if (unusable(item)) return;
      if (value === undefined) setUncontrolled(item.value);
      emit.current?.(item.value);
      close();
    },
    [items, value, close],
  );

  const typeahead = useCallback(
    (char: string) => {
      if (bufferTimer.current) clearTimeout(bufferTimer.current);
      buffer.current += char.toLowerCase();
      bufferTimer.current = setTimeout(() => {
        buffer.current = "";
      }, typeaheadDelay);

      const q = buffer.current;
      const n = items.length;
      const from = activeIndex < 0 ? 0 : activeIndex;
      const start = q.length > 1 ? from : from + 1;
      for (let k = 0; k < n; k++) {
        const i = (start + k) % n;
        const it = items[i];
        if (!unusable(it) && it.label.toLowerCase().startsWith(q)) {
          viaKey.current = true;
          setActiveIndex(i);
          return;
        }
      }
    },
    [items, activeIndex, typeaheadDelay],
  );

  useEffect(() => {
    if (open) listRef.current?.focus();
  }, [open]);

  useEffect(() => {
    if (!open) return;
    const inside = (target: EventTarget | null) =>
      !!target && (rootRef.current?.contains(target as Node) || menuRef.current?.contains(target as Node));
    const onDown = (e: PointerEvent) => {
      if (!inside(e.target)) close(false);
    };
    const onWindowBlur = () => close(false);
    // The menu floats over the page, so it would drift from its button: close it instead.
    const onScroll = (e: Event) => {
      if (!inside(e.target)) close(false);
    };
    const onResize = () => close(false);
    document.addEventListener("pointerdown", onDown, true);
    window.addEventListener("blur", onWindowBlur);
    window.addEventListener("scroll", onScroll, true);
    window.addEventListener("resize", onResize);
    return () => {
      document.removeEventListener("pointerdown", onDown, true);
      window.removeEventListener("blur", onWindowBlur);
      window.removeEventListener("scroll", onScroll, true);
      window.removeEventListener("resize", onResize);
    };
  }, [open, close]);

  useEffect(() => {
    if (!open || activeIndex < 0 || !viaKey.current) return;
    viaKey.current = false;
    itemRefs.current[activeIndex]?.scrollIntoView({ block: "nearest" });
  }, [open, activeIndex]);

  useEffect(
    () => () => {
      if (bufferTimer.current) clearTimeout(bufferTimer.current);
    },
    [],
  );

  const triggerProps = {
    ref: triggerRef,
    type: "button" as const,
    disabled,
    "aria-haspopup": "listbox" as const,
    "aria-expanded": open,
    "aria-controls": open ? listId : undefined,
    onClick: () => (open ? close() : openMenu()),
    onKeyDown: (e: React.KeyboardEvent<HTMLButtonElement>) => {
      if (e.key === "ArrowDown" || e.key === "Enter" || e.key === " ") {
        e.preventDefault();
        openMenu();
      } else if (e.key === "ArrowUp") {
        e.preventDefault();
        openMenu(edge(-1));
      }
    },
  };

  const listProps = {
    ref: listRef,
    id: listId,
    role: "listbox" as const,
    tabIndex: -1,
    "aria-activedescendant": activeIndex >= 0 ? itemId(activeIndex) : undefined,
    onKeyDown: (e: React.KeyboardEvent<HTMLUListElement>) => {
      if (e.key === "ArrowDown" || e.key === "ArrowUp") {
        e.preventDefault();
        const dir = e.key === "ArrowDown" ? 1 : -1;
        viaKey.current = true;
        setActiveIndex((i) => step(i, dir));
      } else if (e.key === "Home" || e.key === "End") {
        e.preventDefault();
        viaKey.current = true;
        setActiveIndex(edge(e.key === "Home" ? 1 : -1));
      } else if (e.key === "Enter" || e.key === " ") {
        e.preventDefault();
        select(activeIndex);
      } else if (e.key === "Escape") {
        e.preventDefault();
        // Only the menu closes, not a dialog it sits in.
        e.stopPropagation();
        close();
      } else if (e.key === "Tab") {
        e.preventDefault();
        close();
      } else if (e.key.length === 1 && !e.metaKey && !e.ctrlKey && !e.altKey) {
        e.preventDefault();
        typeahead(e.key);
      }
    },
  };

  const getItemProps = useCallback(
    (index: number) => ({
      id: itemId(index),
      role: items[index]?.heading ? ("presentation" as const) : ("option" as const),
      "aria-selected": items[index]?.heading ? undefined : index === selectedIndex,
      "aria-disabled": items[index]?.disabled ? (true as const) : undefined,
      ref: (el: HTMLLIElement | null) => {
        itemRefs.current[index] = el;
      },
      onPointerMove: () => {
        if (unusable(items[index])) return;
        viaKey.current = false;
        setActiveIndex(index);
      },
      onClick: () => select(index),
    }),
    [itemId, items, selectedIndex, select],
  );

  return {
    open,
    openMenu,
    close,
    select,
    activeIndex,
    selectedIndex,
    selectedItem: selectedIndex >= 0 ? items[selectedIndex] : null,
    itemId,
    rootRef,
    menuRef,
    triggerRef,
    triggerProps,
    listProps,
    getItemProps,
  };
}

export type DropdownProps = {
  items: DropdownItem[];
  value?: string;
  defaultValue?: string;
  onChange?: (value: string) => void;
  label?: string;
  placeholder?: string;
  disabled?: boolean;
  emptyLabel?: string;
  className?: string;
  defaultOpen?: boolean;
  /** "label" (the original) shows `label` on the button; "value" shows the chosen option. */
  display?: "label" | "value";
  size?: "sm" | "md";
  triggerClassName?: string;
  id?: string;
  "aria-labelledby"?: string;
  "aria-describedby"?: string;
  "aria-invalid"?: boolean;
};

export function Dropdown({
  items,
  value,
  defaultValue,
  onChange,
  label = "Options",
  placeholder = "Select an option",
  disabled = false,
  emptyLabel = "Nothing to choose",
  className = "",
  defaultOpen = false,
  display = "label",
  size = "md",
  triggerClassName,
  id,
  "aria-labelledby": labelledBy,
  "aria-describedby": describedBy,
  "aria-invalid": invalid,
}: DropdownProps) {
  const reduced = useReducedMotion();
  const ownId = useId();
  const triggerId = id ?? ownId;
  const {
    open,
    activeIndex,
    selectedIndex,
    selectedItem,
    rootRef,
    menuRef,
    triggerRef,
    triggerProps,
    listProps,
    getItemProps,
  } = useDropdown({
    items,
    value,
    defaultValue,
    onChange,
    disabled,
    defaultOpen,
  });

  // Where the floating menu goes: under the button, or above it when there is no room below,
  // and lined up with its right edge near the right of the window.
  const [place, setPlace] = useState<{ style: CSSProperties; up: boolean; right: boolean } | null>(null);
  useLayoutEffect(() => {
    if (!open || !triggerRef.current) return;
    const box = triggerRef.current.getBoundingClientRect();
    const up = window.innerHeight - box.bottom < Math.min(MENU_MAX_H, items.length * ROW_H + 12) + 12 && box.top > window.innerHeight - box.bottom;
    const right = box.left + 224 > window.innerWidth - 8;
    setPlace({
      up,
      right,
      style: {
        position: "fixed",
        minWidth: Math.max(224, box.width),
        ...(right ? { right: window.innerWidth - box.right } : { left: box.left }),
        ...(up ? { bottom: window.innerHeight - box.top + 6 } : { top: box.bottom + 6 }),
      },
    });
  }, [open, items.length, triggerRef]);

  const cell = reduced ? NONE : CELL;
  const shown = display === "value" ? (selectedItem?.label ?? placeholder) : label;

  const menu = open && place && (
    <motion.div
      ref={menuRef}
      initial={reduced ? { opacity: 0 } : { opacity: 0, scale: 0.94, y: place.up ? 8 : -8 }}
      animate={{ opacity: 1, scale: 1, y: 0 }}
      exit={{
        opacity: 0,
        scale: 0.97,
        y: place.up ? 6 : -6,
        transition: reduced ? NONE : { duration: 0.12, ease: EXIT },
      }}
      transition={reduced ? NONE : { ...OPEN, opacity: { duration: 0.12, ease: EASE } }}
      // Marks it as a layer above any open dialog: React Aria's dialogs then leave it reachable
      // instead of hiding it and pulling the keyboard focus back.
      data-react-aria-top-layer="true"
      style={{ ...place.style, transformOrigin: `${place.up ? "bottom" : "top"} ${place.right ? "right" : "left"}` }}
      className="z-[200] whitespace-nowrap rounded-[11px] border border-line bg-surface p-[5px] text-left text-ink shadow-[0_1px_2px_rgba(22,48,42,0.06),0_16px_36px_-18px_rgba(22,48,42,0.5)]"
    >
      <ul
        {...listProps}
        aria-label={labelledBy ? undefined : label}
        aria-labelledby={labelledBy}
        className="relative max-h-[216px] overflow-y-auto outline-none [scrollbar-gutter:stable]"
      >
        <motion.span
          aria-hidden
          className="pointer-events-none absolute inset-x-0 top-0 h-8 rounded-[7px] bg-paper"
          initial={false}
          animate={{
            y: activeIndex < 0 ? 0 : activeIndex * ROW_H,
            opacity: activeIndex < 0 ? 0 : 1,
          }}
          transition={reduced ? NONE : { ...SLIDE, opacity: { duration: 0.1, ease: EASE } }}
        />
        {items.map((item, i) => {
          if (item.heading) {
            return (
              <li key={`heading-${item.label}`} {...getItemProps(i)} className="relative flex h-8 items-end px-2.5 pb-1 text-[12px] font-medium text-soft select-none">
                {item.label}
              </li>
            );
          }
          const active = i === activeIndex && !item.disabled;
          const picked = i === selectedIndex;
          return (
            <li
              key={item.value}
              {...getItemProps(i)}
              className={`relative flex h-8 cursor-default select-none items-center rounded-[7px] px-2.5 text-[14px] ${
                item.disabled ? "text-soft/70" : active ? "text-ink" : "text-ink/85"
              }`}
            >
              <span className="relative flex min-w-0 flex-1 items-center gap-3">
                <span className="truncate">{item.label}</span>
                {item.hint ? <span className="ml-auto shrink-0 font-mono text-[10.5px] text-soft">{item.hint}</span> : null}
              </span>
              <motion.span
                aria-hidden
                initial={false}
                animate={{ opacity: picked ? 1 : 0, scale: picked ? 1 : 0.7 }}
                transition={cell}
                className="relative ml-2 flex size-[14px] shrink-0 items-center justify-center text-brand"
              >
                <svg viewBox="0 0 14 14" className="size-[14px]">
                  <path d="M3 7.4 5.8 10.2 11 4.4" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round" />
                </svg>
              </motion.span>
            </li>
          );
        })}

        {items.length === 0 && (
          <li role="presentation" className="flex h-8 items-center px-2.5 text-[14px] text-soft">
            {emptyLabel}
          </li>
        )}
      </ul>
    </motion.div>
  );

  return (
    <div ref={rootRef} className={`relative inline-block text-left ${className}`}>
      <button
        {...triggerProps}
        id={triggerId}
        aria-labelledby={labelledBy ? `${labelledBy} ${triggerId}` : undefined}
        aria-describedby={describedBy}
        aria-invalid={invalid || undefined}
        className={cx(
          "flex w-full select-none items-center justify-between gap-2 whitespace-nowrap rounded-[9px] border border-line bg-surface font-medium text-ink outline-none transition-[box-shadow,border-color] duration-150 disabled:cursor-not-allowed disabled:opacity-50",
          size === "sm" ? "h-7 px-2.5 text-[13px]" : "h-9 px-3 text-[14px]",
          invalid && "border-brick",
          open
            ? "shadow-[inset_0_1px_2px_rgba(22,48,42,0.09)]"
            : "shadow-[0_1px_2px_rgba(22,48,42,0.06),0_4px_10px_-8px_rgba(22,48,42,0.45)] hover:border-soft hover:shadow-[0_1px_2px_rgba(22,48,42,0.06),0_8px_18px_-12px_rgba(22,48,42,0.5)] focus-visible:border-[#265a8f] focus-visible:shadow-[0_0_0_2px_rgba(38,90,143,0.35)]",
          triggerClassName,
        )}
      >
        {/* The name a screen reader hears: the field's label when there is one, then the choice. */}
        <span className="sr-only">
          {labelledBy ? (selectedItem ? selectedItem.label : placeholder) : `${label}: ${selectedItem ? selectedItem.label : placeholder}`}
        </span>
        <span aria-hidden className="truncate">{shown}</span>
        <motion.svg
          aria-hidden
          viewBox="0 0 12 12"
          className="size-3 shrink-0 opacity-70"
          initial={false}
          animate={{ rotate: open ? 180 : 0 }}
          transition={reduced ? NONE : NUDGE}
        >
          <path d="M3 4.75 6 7.75 9 4.75" fill="none" stroke="currentColor" strokeWidth="1.4" strokeLinecap="round" strokeLinejoin="round" />
        </motion.svg>
      </button>
      {createPortal(<AnimatePresence>{menu}</AnimatePresence>, document.body)}
    </div>
  );
}

export default Dropdown;
