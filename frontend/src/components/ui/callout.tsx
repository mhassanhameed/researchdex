import { CircleAlert, CircleCheck, Info, TriangleAlert } from "lucide-react";
import type { ReactNode } from "react";
import { cn } from "@/lib/cn";

const STYLES = {
  info: { box: "border-info-line bg-info-bg", icon: "text-info", Icon: Info },
  success: { box: "border-success-line bg-success-bg", icon: "text-success", Icon: CircleCheck },
  warning: { box: "border-warning-line bg-warning-bg", icon: "text-warning", Icon: TriangleAlert },
  danger: { box: "border-danger-line bg-danger-bg", icon: "text-danger", Icon: CircleAlert },
  neutral: { box: "border-line bg-raised", icon: "text-muted", Icon: Info },
} as const;

/**
 * A message box. Expected conditions (a waiting step, a deliberate limit) are `info` or
 * `neutral`; only something that went wrong is `danger`, and only that one is an alert.
 */
export function Callout({
  tone = "info",
  title,
  children,
  actions,
  className,
}: {
  tone?: keyof typeof STYLES;
  title?: ReactNode;
  children?: ReactNode;
  actions?: ReactNode;
  className?: string;
}) {
  const style = STYLES[tone];
  return (
    <div
      role={tone === "danger" ? "alert" : undefined}
      className={cn("flex gap-3 rounded-lg border p-3 text-sm text-ink", style.box, className)}
    >
      <style.Icon aria-hidden className={cn("mt-0.5 size-4 shrink-0", style.icon)} />
      <div className="grid min-w-0 flex-1 gap-1">
        {title ? <p className="font-medium">{title}</p> : null}
        {children ? <div className="measure text-ink-soft">{children}</div> : null}
        {actions ? <div className="mt-1 flex flex-wrap gap-2">{actions}</div> : null}
      </div>
    </div>
  );
}
