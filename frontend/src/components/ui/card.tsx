import type { ComponentProps, ReactNode } from "react";
import { cn } from "@/lib/cn";

/**
 * A surface. Cards size to their content (never stretched by a grid row: items-start).
 * `spotlight`: a soft glow follows the pointer on desktop (cards you can act on or explore).
 */
export function Card({
  className,
  spotlight = false,
  ...props
}: ComponentProps<"div"> & { spotlight?: boolean }) {
  return (
    <div
      className={cn(
        "min-w-0 self-start rounded-lg border border-line bg-surface shadow-xs",
        spotlight && "spotlight transition-[border-color,box-shadow] hover:border-a-200",
        className,
      )}
      {...props}
    />
  );
}

export function CardHeader({
  title,
  description,
  actions,
  className,
  as: Heading = "h3",
}: {
  title: ReactNode;
  description?: ReactNode;
  actions?: ReactNode;
  className?: string;
  as?: "h2" | "h3" | "h4";
}) {
  return (
    <div
      className={cn(
        "flex flex-wrap items-start justify-between gap-x-4 gap-y-2 px-4 pt-4",
        className,
      )}
    >
      <div className="grid min-w-0 gap-0.5">
        <Heading className="text-md font-semibold text-ink">{title}</Heading>
        {description ? <p className="text-sm text-muted">{description}</p> : null}
      </div>
      {actions ? <div className="flex shrink-0 flex-wrap items-center gap-2">{actions}</div> : null}
    </div>
  );
}

export function CardBody({ className, ...props }: ComponentProps<"div">) {
  return <div className={cn("grid gap-3 p-4", className)} {...props} />;
}

export function CardFooter({ className, ...props }: ComponentProps<"div">) {
  return (
    <div
      className={cn("flex flex-wrap items-center gap-3 border-t border-line px-4 py-3", className)}
      {...props}
    />
  );
}
