import * as Primitive from "@radix-ui/react-dialog";
import type { ReactNode } from "react";

/**
 * A centred dialog for a decision (a bottom sheet on a phone). Focus is trapped and returned on
 * close; Escape and the backdrop close it unless `busy`.
 */
export function Dialog({
  open,
  onOpenChange,
  title,
  description,
  children,
  footer,
  busy = false,
  testId,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  title: string;
  description?: ReactNode;
  children?: ReactNode;
  footer: ReactNode;
  busy?: boolean;
  testId?: string;
}) {
  return (
    <Primitive.Root open={open} onOpenChange={(next) => (busy ? undefined : onOpenChange(next))}>
      <Primitive.Portal>
        <Primitive.Overlay className="fixed inset-0 z-40 animate-fade-in bg-scrim backdrop-blur-[2px]" />
        <Primitive.Content
          data-testid={testId}
          className="fixed inset-x-0 bottom-0 z-50 grid max-h-[90dvh] animate-rise-in gap-4 overflow-y-auto rounded-t-xl border border-line-strong bg-surface p-5 shadow-lg dark:shadow-[var(--shadow-lg),0_0_60px_-20px_var(--color-glow)] focus:outline-none sm:inset-x-auto sm:top-1/2 sm:bottom-auto sm:left-1/2 sm:w-full sm:max-w-md sm:-translate-x-1/2 sm:-translate-y-1/2 sm:animate-pop-in sm:rounded-xl"
        >
          <div className="grid gap-1.5">
            <Primitive.Title className="text-lg font-semibold text-ink">{title}</Primitive.Title>
            {description ? (
              <Primitive.Description className="text-sm text-muted">
                {description}
              </Primitive.Description>
            ) : (
              <Primitive.Description className="sr-only">{title}</Primitive.Description>
            )}
          </div>
          {children}
          <div className="flex flex-col-reverse gap-2 sm:flex-row sm:justify-end">{footer}</div>
        </Primitive.Content>
      </Primitive.Portal>
    </Primitive.Root>
  );
}
