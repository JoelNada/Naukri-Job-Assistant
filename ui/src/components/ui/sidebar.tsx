/**
 * Hover-to-expand sidebar, adapted from the Aceternity sidebar component.
 * Changes from the original: no Next.js (links are buttons that call the app's own page switcher),
 * the app's palette instead of neutral greys, and a "pinned" option that keeps it open.
 */
import { cn } from "@/lib/utils";
import { AnimatePresence, motion } from "motion/react";
import { Menu, X } from "lucide-react";
import React, { createContext, useContext, useState } from "react";

export interface SidebarLinkItem {
  label: string;
  icon: React.ReactNode;
  onClick?: () => void;
  active?: boolean;
  /** Matches a data-tour attribute, for the what's new tour. */
  tour?: string;
}

interface SidebarContextProps {
  open: boolean;
  setOpen: React.Dispatch<React.SetStateAction<boolean>>;
  animate: boolean;
}

const SidebarContext = createContext<SidebarContextProps | undefined>(undefined);

export const useSidebar = () => {
  const context = useContext(SidebarContext);
  if (!context) throw new Error("useSidebar must be used within a SidebarProvider");
  return context;
};

export const SidebarProvider = ({
  children,
  open: openProp,
  setOpen: setOpenProp,
  animate = true,
}: {
  children: React.ReactNode;
  open?: boolean;
  setOpen?: React.Dispatch<React.SetStateAction<boolean>>;
  animate?: boolean;
}) => {
  const [openState, setOpenState] = useState(false);
  const open = openProp !== undefined ? openProp : openState;
  const setOpen = setOpenProp !== undefined ? setOpenProp : setOpenState;
  return <SidebarContext.Provider value={{ open, setOpen, animate }}>{children}</SidebarContext.Provider>;
};

export const Sidebar = (props: {
  children: React.ReactNode;
  open?: boolean;
  setOpen?: React.Dispatch<React.SetStateAction<boolean>>;
  animate?: boolean;
}) => <SidebarProvider {...props} />;

export const SidebarBody = (props: React.ComponentProps<typeof motion.div>) => (
  <>
    <DesktopSidebar {...props} />
    <MobileSidebar {...(props as React.ComponentProps<"div">)} />
  </>
);

export const SIDEBAR_CLOSED = 68;
export const SIDEBAR_OPEN = 232;

/** Hovering opens the sidebar over the page, so the page does not jump; pinned (animate off) it takes its own space. */
export const DesktopSidebar = ({ className, children, ...props }: React.ComponentProps<typeof motion.div>) => {
  const { open, setOpen, animate } = useSidebar();
  return (
    <div className="relative z-30 hidden h-full shrink-0 md:block" style={{ width: animate ? SIDEBAR_CLOSED : SIDEBAR_OPEN }}>
      <motion.div
        className={cn(
          "absolute inset-y-0 left-0 flex h-full flex-col overflow-hidden border-r border-line bg-surface px-3 py-3 transition-shadow duration-300",
          animate && open && "shadow-[12px_0_32px_-12px_rgb(22_48_42/0.28)]",
          className,
        )}
        initial={false}
        animate={{ width: animate ? (open ? SIDEBAR_OPEN : SIDEBAR_CLOSED) : SIDEBAR_OPEN }}
        transition={{ type: "spring", bounce: 0, duration: 0.35 }}
        onMouseEnter={() => setOpen(true)}
        onMouseLeave={() => setOpen(false)}
        onFocus={() => setOpen(true)}
        onBlur={(event: React.FocusEvent<HTMLDivElement>) => {
          if (!event.currentTarget.contains(event.relatedTarget as Node | null)) setOpen(false);
        }}
        {...props}
      >
        {children}
      </motion.div>
    </div>
  );
};

export const MobileSidebar = ({ className, children, ...props }: React.ComponentProps<"div">) => {
  const { open, setOpen } = useSidebar();
  return (
    <div className="flex h-12 w-full shrink-0 items-center justify-between border-b border-line bg-surface px-3 md:hidden" {...props}>
      <span className="font-semibold">Naukri Job Assistant</span>
      <button type="button" aria-label="Open menu" aria-expanded={open} onClick={() => setOpen(!open)} className="rounded-md p-1.5 text-ink hover:bg-paper">
        <Menu aria-hidden className="size-5" />
      </button>
      <AnimatePresence>
        {open && (
          <motion.div
            initial={{ x: "-100%", opacity: 0 }}
            animate={{ x: 0, opacity: 1 }}
            exit={{ x: "-100%", opacity: 0 }}
            transition={{ duration: 0.3, ease: "easeInOut" }}
            className={cn("fixed inset-0 z-[100] flex h-full w-full flex-col justify-between bg-surface p-6", className)}
          >
            <button type="button" aria-label="Close menu" onClick={() => setOpen(false)} className="absolute top-5 right-5 z-50 rounded-md p-1.5 text-ink hover:bg-paper">
              <X aria-hidden className="size-5" />
            </button>
            {children}
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  );
};

export const SidebarLink = ({ link, className }: { link: SidebarLinkItem; className?: string }) => {
  const { open, animate, setOpen } = useSidebar();
  const shown = !animate || open;
  return (
    <button
      type="button"
      aria-label={link.label}
      title={shown ? undefined : link.label}
      aria-current={link.active ? "page" : undefined}
      data-tour={link.tour}
      onClick={() => {
        link.onClick?.();
        // Closes the full-screen menu on small windows.
        if (window.innerWidth < 768) setOpen(false);
      }}
      className={cn(
        "group/sidebar relative flex h-11 w-full shrink-0 items-center gap-3 rounded-lg px-[11px] text-left font-medium whitespace-nowrap transition-colors",
        link.active ? "text-white" : "text-soft hover:bg-paper hover:text-ink",
        className,
      )}
    >
      {link.active && <motion.span layoutId="sidebar-active" aria-hidden className="absolute inset-0 rounded-lg bg-brand" transition={{ type: "spring", bounce: 0.15, duration: 0.45 }} />}
      <span className="relative grid size-5 shrink-0 place-items-center">{link.icon}</span>
      <motion.span
        initial={false}
        animate={{ display: shown ? "inline-block" : "none", opacity: shown ? 1 : 0 }}
        className="relative inline-block !m-0 !p-0 whitespace-pre transition duration-150 group-hover/sidebar:translate-x-1"
      >
        {link.label}
      </motion.span>
    </button>
  );
};
