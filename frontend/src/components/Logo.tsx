/** The ResearchDex mark: a page with a check, in the accent colour. */
export function Logo({
  withName = true,
  compact = false,
}: {
  withName?: boolean;
  /** Hide the wordmark (kept for screen readers) below the `sm` width. */
  compact?: boolean;
}) {
  return (
    <span className="inline-flex items-center gap-2">
      <svg aria-hidden viewBox="0 0 24 24" className="size-6 shrink-0">
        <rect x="2" y="2" width="20" height="20" rx="6" fill="var(--color-accent)" />
        <path
          d="M8 7.5h5.5M8 11h8M8 14.5h3.5"
          stroke="var(--color-on-accent)"
          strokeWidth="1.6"
          strokeLinecap="round"
          opacity="0.85"
        />
        <path
          d="m13.5 15.2 1.8 1.8 3.2-3.6"
          stroke="var(--color-on-accent)"
          strokeWidth="1.8"
          fill="none"
          strokeLinecap="round"
          strokeLinejoin="round"
        />
      </svg>
      {withName ? (
        <span
          className={`text-[15px] font-semibold tracking-tight text-ink ${compact ? "max-sm:sr-only" : ""}`}
        >
          ResearchDex
        </span>
      ) : (
        <span className="sr-only">ResearchDex</span>
      )}
    </span>
  );
}
