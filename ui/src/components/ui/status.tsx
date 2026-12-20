import { cva, type VariantProps } from "class-variance-authority";
import { Slot as SlotPrimitive } from "radix-ui";
import type * as React from "react";
import { cn } from "@/lib/utils";

/**
 * A status pill with a coloured dot, in the app's palette: green for done, marigold for waiting on someone,
 * sky for scheduled or informational, brick for problems, grey for neutral. The dot only pulses when the
 * status is live (something is happening now), and never when Windows asks for fewer animations.
 */
const statusVariants = cva(
  "inline-flex w-fit shrink-0 items-center gap-1.5 overflow-hidden whitespace-nowrap rounded-full border px-2.5 py-1 text-[13px] font-medium transition-colors",
  {
    variants: {
      variant: {
        default: "border-line bg-mute-tint text-soft **:data-[slot=status-indicator]:bg-soft",
        success: "border-brand/20 bg-brand-tint text-brand-deep **:data-[slot=status-indicator]:bg-brand",
        error: "border-brick/20 bg-brick-tint text-brick **:data-[slot=status-indicator]:bg-brick",
        warning: "border-marigold/40 bg-marigold-tint text-marigold-ink **:data-[slot=status-indicator]:bg-marigold",
        info: "border-sky/20 bg-sky-tint text-sky **:data-[slot=status-indicator]:bg-sky",
        /** The best outcome, such as an offer. */
        strong: "border-brand-deep bg-brand-deep text-white **:data-[slot=status-indicator]:bg-marigold",
        /** On the dark green automation panel. */
        dark: "border-white/15 bg-white/12 text-white **:data-[slot=status-indicator]:bg-white/60",
      },
    },
    defaultVariants: {
      variant: "default",
    },
  },
);

interface StatusProps extends VariantProps<typeof statusVariants>, React.ComponentProps<"div"> {
  asChild?: boolean;
}

function Status(props: StatusProps) {
  const { className, variant = "default", asChild, ...rootProps } = props;
  const RootPrimitive = asChild ? SlotPrimitive.Slot : "div";
  return <RootPrimitive data-slot="status" data-variant={variant} {...rootProps} className={cn(statusVariants({ variant }), className)} />;
}

function StatusIndicator(props: React.ComponentProps<"div"> & { live?: boolean }) {
  const { className, live, ...indicatorProps } = props;
  return (
    <div
      data-slot="status-indicator"
      aria-hidden
      {...indicatorProps}
      className={cn(
        "relative flex size-2 shrink-0 rounded-full",
        live && "before:absolute before:inset-0 before:rounded-full before:bg-inherit motion-safe:before:animate-ping",
        "after:absolute after:inset-[2px] after:rounded-full after:bg-inherit",
        className,
      )}
    />
  );
}

function StatusLabel(props: React.ComponentProps<"div">) {
  const { className, ...labelProps } = props;
  return <div data-slot="status-label" {...labelProps} className={cn("leading-none", className)} />;
}

export { Status, StatusIndicator, StatusLabel, statusVariants };
export type StatusVariant = NonNullable<VariantProps<typeof statusVariants>["variant"]>;

export default Status;
