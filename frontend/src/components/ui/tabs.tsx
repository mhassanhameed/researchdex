import * as Primitive from "@radix-ui/react-tabs";
import { useCallback, useEffect, useRef, type ComponentProps, type ReactNode } from "react";
import { cn } from "@/lib/cn";

export const Tabs = Primitive.Root;

/**
 * A horizontal tab bar. On a narrow screen it scrolls sideways instead of wrapping or clipping:
 * the edge it can still scroll towards fades out, and the active tab is brought into view
 * (also when the keyboard arrows move to a tab that is off screen).
 */
export function TabList({ className, children, ...props }: ComponentProps<typeof Primitive.List>) {
  const list = useRef<HTMLDivElement>(null);
  const bar = useRef<HTMLSpanElement>(null);

  const measure = useCallback(() => {
    const el = list.current;
    if (!el) return;
    const max = el.scrollWidth - el.clientWidth;
    el.dataset.fadeLeft = String(el.scrollLeft > 2);
    el.dataset.fadeRight = String(el.scrollLeft < max - 2);
  }, []);

  useEffect(() => {
    const el = list.current;
    if (!el) return;
    const reveal = () => {
      const active = el.querySelector<HTMLElement>('[role="tab"][data-state="active"]');
      if (!active) return;
      // One indicator slides to the active tab (design v2); CSS transitions it.
      if (bar.current) {
        bar.current.style.transform = `translateX(${active.offsetLeft}px)`;
        bar.current.style.width = `${active.offsetWidth}px`;
        bar.current.dataset.ready = "true";
      }
      // Scroll the bar only (never the page): centre the active tab in it.
      const target = active.offsetLeft - (el.clientWidth - active.offsetWidth) / 2;
      el.scrollTo({ left: Math.max(0, target), behavior: "auto" });
      measure();
    };
    reveal();
    const resize = new ResizeObserver(() => {
      reveal();
    });
    resize.observe(el);
    // Radix marks the active trigger with data-state: follow it wherever it changes from.
    const state = new MutationObserver(reveal);
    state.observe(el, { attributes: true, attributeFilter: ["data-state"], subtree: true });
    return () => {
      resize.disconnect();
      state.disconnect();
    };
  }, [measure]);

  return (
    <Primitive.List
      ref={list}
      onScroll={measure}
      className={cn(
        "scroll-fade relative -mb-px flex gap-1 overflow-x-auto overscroll-x-contain [scrollbar-width:none] [&::-webkit-scrollbar]:hidden",
        className,
      )}
      {...props}
    >
      {children}
      <span
        ref={bar}
        aria-hidden
        className="pointer-events-none absolute bottom-0 left-0 h-0.5 w-0 rounded-full bg-signal opacity-0 shadow-[0_0_12px_var(--color-glow)] data-[ready=true]:opacity-100 data-[ready=true]:transition-[transform,width] data-[ready=true]:duration-300 data-[ready=true]:ease-(--ease-out-expo)"
      />
    </Primitive.List>
  );
}

export function Tab({
  className,
  children,
  count,
  ...props
}: ComponentProps<typeof Primitive.Trigger> & { count?: ReactNode }) {
  return (
    <Primitive.Trigger
      className={cn(
        "inline-flex min-h-11 shrink-0 items-center gap-1.5 border-b-2 border-transparent px-3 text-sm font-medium whitespace-nowrap text-muted",
        "rounded-t-md transition-colors hover:text-ink active:bg-n-100 disabled:opacity-50 data-[state=active]:text-ink forced-colors:data-[state=active]:underline forced-colors:data-[state=active]:decoration-2",
        "focus-visible:-outline-offset-2",
        className,
      )}
      {...props}
    >
      {children}
      {count !== undefined && count !== null ? (
        <span className="rounded-full bg-n-100 px-1.5 text-xs text-muted tabular">{count}</span>
      ) : null}
    </Primitive.Trigger>
  );
}

export function TabPanel({ className, ...props }: ComponentProps<typeof Primitive.Content>) {
  return (
    <Primitive.Content
      className={cn("min-w-0 animate-rise-in focus-visible:outline-none", className)}
      {...props}
    />
  );
}
