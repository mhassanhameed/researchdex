import type { LucideIcon } from "lucide-react";
import type { ReactNode } from "react";
import { cn } from "@/lib/cn";

export function EmptyState({
  icon: Icon,
  title,
  children,
  action,
  className,
}: {
  icon?: LucideIcon;
  title: ReactNode;
  children?: ReactNode;
  action?: ReactNode;
  className?: string;
}) {
  return (
    <div
      className={cn(
        "grid justify-items-center gap-2 rounded-lg border border-dashed border-line-strong bg-raised px-6 py-10 text-center",
        className,
      )}
    >
      {Icon ? (
        <span className="mb-1 grid size-10 place-items-center rounded-full bg-n-100 text-muted">
          <Icon aria-hidden className="size-5" />
        </span>
      ) : null}
      <p className="text-md font-medium text-ink">{title}</p>
      {children ? <div className="measure text-sm text-muted">{children}</div> : null}
      {action ? <div className="mt-2">{action}</div> : null}
    </div>
  );
}
