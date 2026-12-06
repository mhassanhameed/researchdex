import * as Primitive from "@radix-ui/react-tabs";
import type { ComponentProps, ReactNode } from "react";
import { cn } from "@/lib/cn";

export const Tabs = Primitive.Root;

/** A horizontal tab bar that scrolls sideways on a phone instead of wrapping. */
export function TabList({ className, ...props }: ComponentProps<typeof Primitive.List>) {
  return (
    <Primitive.List
      className={cn(
        "-mb-px flex gap-1 overflow-x-auto [scrollbar-width:none] [&::-webkit-scrollbar]:hidden",
        className,
      )}
      {...props}
    />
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
        "transition-colors hover:text-ink data-[state=active]:border-accent data-[state=active]:text-ink",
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
      className={cn("min-w-0 animate-fade-in focus-visible:outline-none", className)}
      {...props}
    />
  );
}
