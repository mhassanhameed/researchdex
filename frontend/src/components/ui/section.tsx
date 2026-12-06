import { useId, type ReactNode } from "react";
import { cn } from "@/lib/cn";

export function Section({
  title,
  description,
  actions,
  children,
  className,
  level = 2,
}: {
  title: ReactNode;
  description?: ReactNode;
  actions?: ReactNode;
  children: ReactNode;
  className?: string;
  level?: 2 | 3;
}) {
  const id = useId();
  const Heading = level === 2 ? "h2" : "h3";
  return (
    <section aria-labelledby={id} className={cn("grid min-w-0 gap-3", className)}>
      <div className="flex flex-wrap items-end justify-between gap-x-4 gap-y-2">
        <div className="grid min-w-0 gap-1">
          <Heading
            id={id}
            className={cn(
              "font-semibold tracking-tight text-ink",
              level === 2 ? "text-lg" : "text-md",
            )}
          >
            {title}
          </Heading>
          {description ? <p className="measure text-sm text-muted">{description}</p> : null}
        </div>
        {actions ? <div className="flex flex-wrap items-center gap-2">{actions}</div> : null}
      </div>
      {children}
    </section>
  );
}
