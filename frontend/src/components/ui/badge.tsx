import { cva, type VariantProps } from "class-variance-authority";
import type { ComponentProps } from "react";
import { cn } from "@/lib/cn";

export const badgeVariants = cva(
  "inline-flex max-w-full items-center gap-1 whitespace-nowrap rounded-full border px-2 py-0.5 text-xs font-medium [&_svg]:size-3.5 [&_svg]:shrink-0",
  {
    variants: {
      tone: {
        neutral: "border-line-strong bg-n-50 text-ink-soft",
        accent: "border-a-200 bg-a-50 text-a-700",
        success: "border-success-line bg-success-bg text-success",
        warning: "border-warning-line bg-warning-bg text-warning",
        danger: "border-danger-line bg-danger-bg text-danger",
        info: "border-info-line bg-info-bg text-info",
      },
      shape: { pill: "rounded-full", square: "rounded-sm" },
    },
    defaultVariants: { tone: "neutral", shape: "pill" },
  },
);

export type Tone = NonNullable<VariantProps<typeof badgeVariants>["tone"]>;

export function Badge({
  className,
  tone,
  shape,
  ...props
}: ComponentProps<"span"> & VariantProps<typeof badgeVariants>) {
  return <span className={cn(badgeVariants({ tone, shape }), className)} {...props} />;
}
