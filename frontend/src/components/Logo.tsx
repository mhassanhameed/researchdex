import { useId } from "react";

/**
 * The ResearchDex mark (design v2): a page whose line of text is joined by a luminous evidence
 * thread to a verified point. The tile carries the signature gradient in mid-tones that hold in both themes.
 */
export function LogoMark({ className = "size-7" }: { className?: string }) {
  const id = useId();
  return (
    <svg aria-hidden viewBox="0 0 32 32" className={`${className} shrink-0`}>
      <defs>
        <linearGradient id={`${id}-g`} x1="0" y1="0" x2="1" y2="1">
          <stop offset="0" stopColor="#00a3b2" />
          <stop offset="0.6" stopColor="#2f6fe0" />
          <stop offset="1" stopColor="#7a5ae6" />
        </linearGradient>
      </defs>
      <rect x="1" y="1" width="30" height="30" rx="9" fill={`url(#${id}-g)`} />
      <rect
        x="1.5"
        y="1.5"
        width="29"
        height="29"
        rx="8.5"
        fill="none"
        stroke="white"
        strokeOpacity="0.25"
      />
      <path d="M8 10h9M8 14.5h6" stroke="white" strokeWidth="2" strokeLinecap="round" />
      <path
        d="M17 10c5 0 5 12 6.2 12"
        fill="none"
        stroke="white"
        strokeWidth="1.6"
        strokeLinecap="round"
        strokeOpacity="0.9"
      />
      <circle cx="23.2" cy="22" r="2.6" fill="white" />
    </svg>
  );
}

export function Logo({
  withName = true,
  compact = false,
}: {
  withName?: boolean;
  /** Hide the wordmark (kept for screen readers) below the `sm` width. */
  compact?: boolean;
}) {
  return (
    <span className="inline-flex items-center gap-2.5">
      <LogoMark />
      {withName ? (
        <span
          className={`font-display text-[17px] font-[720] tracking-[-0.02em] text-ink ${compact ? "max-sm:sr-only" : ""}`}
        >
          ResearchDex
        </span>
      ) : (
        <span className="sr-only">ResearchDex</span>
      )}
    </span>
  );
}
