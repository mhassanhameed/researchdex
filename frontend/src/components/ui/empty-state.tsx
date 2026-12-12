import type { LucideIcon } from "lucide-react";
import type { ReactNode } from "react";
import { cn } from "@/lib/cn";

export function EmptyState({
  icon: Icon,
  art,
  title,
  children,
  action,
  className,
}: {
  icon?: LucideIcon;
  /** A small illustration from `components/illustrations` (shown instead of the icon). */
  art?: ReactNode;
  title: ReactNode;
  children?: ReactNode;
  action?: ReactNode;
  className?: string;
}) {
  return (
    <div
      className={cn(
        "grid justify-items-center gap-2 rounded-lg border border-dashed border-line-strong bg-raised bg-graticule px-6 py-10 text-center",
        className,
      )}
    >
      {art ? (
        <div className="mb-2">{art}</div>
      ) : Icon ? (
        <span className="mb-1 grid size-10 place-items-center rounded-full bg-n-100 text-muted">
          <Icon aria-hidden className="size-5" />
        </span>
      ) : null}
      <p className="font-display text-xl font-[680] text-ink">{title}</p>
      {children ? <div className="measure text-sm text-muted">{children}</div> : null}
      {action ? <div className="mt-2">{action}</div> : null}
    </div>
  );
}
