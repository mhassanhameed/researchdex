import type { ReactNode } from "react";
import { cn } from "@/lib/cn";

export function KeyValue({
  items,
  className,
  mono = false,
}: {
  items: [ReactNode, ReactNode][];
  className?: string;
  mono?: boolean;
}) {
  return (
    <dl
      className={cn(
        "grid grid-cols-1 gap-x-6 gap-y-2 text-sm sm:grid-cols-[minmax(8rem,max-content)_minmax(0,1fr)]",
        className,
      )}
    >
      {items.map(([key, value], i) => (
        <div key={i} className="contents">
          <dt className="text-muted">{key}</dt>
          <dd className={cn("min-w-0 break-words text-ink", mono && "font-mono text-xs")}>
            {value}
          </dd>
        </div>
      ))}
    </dl>
  );
}
