import { useId, type ComponentProps } from "react";
import { ErrorNote } from "@/components/ErrorNote";
import { cn } from "@/lib/cn";

/** Inputs are 16px on phones (iOS zooms into anything smaller), 14px from `sm`. */
export const inputClass = cn(
  "min-h-11 w-full rounded-md border border-line-strong bg-surface px-3 text-base text-ink shadow-xs max-sm:text-[16px] sm:min-h-9",
  "transition-[border-color,box-shadow] duration-150 placeholder:text-n-500 hover:border-n-300 focus-visible:border-accent focus-visible:shadow-[0_0_0_3px_var(--color-a-100),0_0_20px_-6px_var(--color-glow)] focus-visible:outline-none",
  "disabled:cursor-not-allowed disabled:bg-n-50 disabled:text-muted aria-invalid:border-danger",
);

type FieldProps = ComponentProps<"input"> & { label: string; hint?: string; error?: string };

export function Field({ label, hint, error, className, ...props }: FieldProps) {
  const id = useId();
  const hintId = `${id}-hint`;
  const errorId = `${id}-error`;
  const describedBy = [hint ? hintId : null, error ? errorId : null].filter(Boolean).join(" ");
  return (
    <div className="grid gap-1.5">
      <label htmlFor={id} className="text-sm font-medium text-ink">
        {label}
      </label>
      <input
        id={id}
        aria-describedby={describedBy || undefined}
        aria-invalid={error ? true : undefined}
        className={cn(inputClass, className)}
        {...props}
      />
      {hint ? (
        <p id={hintId} className="text-sm text-muted">
          {hint}
        </p>
      ) : null}
      {error ? <ErrorNote id={errorId} message={error} /> : null}
    </div>
  );
}
