import { Slot } from "@radix-ui/react-slot";
import { cva, type VariantProps } from "class-variance-authority";
import { Loader2 } from "lucide-react";
import type { ComponentProps } from "react";
import { cn } from "@/lib/cn";

export const buttonVariants = cva(
  [
    "inline-flex min-h-11 select-none items-center justify-center gap-2 whitespace-nowrap rounded-md",
    "font-medium transition-[background-color,border-color,color,box-shadow,transform] duration-150 ease-(--ease-standard)",
    // A springy press: down fast, back with a little overshoot.
    "active:scale-[0.97] active:duration-75 motion-reduce:active:scale-100",
    "disabled:pointer-events-none disabled:opacity-50 aria-disabled:pointer-events-none aria-disabled:opacity-50",
    "sm:min-h-9 [&_svg]:size-4 [&_svg]:shrink-0",
  ],
  {
    variants: {
      variant: {
        primary:
          "bg-accent text-on-accent shadow-[inset_0_1px_0_rgb(255_255_255/0.18),var(--shadow-xs)] hover:bg-accent-strong hover:shadow-[inset_0_1px_0_rgb(255_255_255/0.18),0_0_20px_-6px_var(--color-glow)] active:bg-accent-pressed focus-visible:outline-offset-2",
        /** The one call-to-action of a screen: the signature gradient, a slowly turning border. */
        signal: [
          "relative isolate border-signal text-on-signal shadow-[0_8px_28px_-10px_var(--color-glow)] [--signal-fill:var(--color-signal-fill)]",
          "hover:shadow-[0_10px_36px_-8px_var(--color-glow)] focus-visible:outline-offset-3",
          "[&_svg]:transition-transform hover:[&_svg:last-child]:translate-x-0.5",
        ],
        secondary:
          "border border-line-strong bg-surface text-ink shadow-xs hover:border-a-300 hover:bg-raised active:bg-n-100",
        ghost: "text-ink-soft hover:bg-n-100 hover:text-ink active:bg-n-150",
        danger:
          "bg-danger-solid text-on-danger shadow-xs hover:bg-danger-solid-hover active:bg-danger-solid-pressed",
        link: "min-h-0 px-0 text-accent underline-offset-4 hover:underline sm:min-h-0",
      },
      size: {
        sm: "px-2.5 text-sm",
        md: "px-3.5 text-sm",
        lg: "px-5 text-base sm:min-h-11",
      },
    },
    compoundVariants: [{ variant: "link", className: "px-0" }],
    defaultVariants: { variant: "primary", size: "md" },
  },
);

type ButtonProps = ComponentProps<"button"> &
  VariantProps<typeof buttonVariants> & { asChild?: boolean; loading?: boolean };

/** `quiet` is the Stage 1-7 name of `secondary`, kept so older call sites read the same. */
export function Button({
  className,
  variant,
  size,
  asChild = false,
  loading = false,
  children,
  disabled,
  ...props
}: Omit<ButtonProps, "variant"> & { variant?: ButtonProps["variant"] | "quiet" }) {
  const Component = asChild ? Slot : "button";
  const resolved = variant === "quiet" ? "secondary" : variant;
  return (
    <Component
      className={cn(buttonVariants({ variant: resolved, size }), className)}
      disabled={asChild ? undefined : disabled || loading}
      aria-busy={loading || undefined}
      {...props}
    >
      {asChild ? (
        children
      ) : (
        <>
          {loading ? <Loader2 aria-hidden className="animate-spin" /> : null}
          {children}
        </>
      )}
    </Component>
  );
}
