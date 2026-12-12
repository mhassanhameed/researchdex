/**
 * Small original illustrations for empty states and the 404 (design v2). Abstract and geometric,
 * drawn in the theme's tokens, decorative only (aria-hidden): the words beside them carry the
 * meaning.
 */
const common = {
  "aria-hidden": true,
  fill: "none",
  strokeLinecap: "round" as const,
  strokeLinejoin: "round" as const,
};

/** A page with lines of text, one joined by a thread to a waiting point: "start a study". */
export function PaperThreadArt({ className = "h-24 w-36" }: { className?: string }) {
  return (
    <svg viewBox="0 0 144 96" className={className} {...common}>
      <rect
        x="18"
        y="10"
        width="54"
        height="72"
        rx="6"
        fill="var(--color-surface)"
        stroke="var(--color-line-strong)"
      />
      <path
        d="M28 24h30M28 32h34M28 40h22M28 48h30M28 56h18"
        stroke="var(--color-n-300)"
        strokeWidth="3"
      />
      <path d="M50 40h6" stroke="var(--color-accent)" strokeWidth="3" />
      <path
        d="M58 40c26 0 30 30 56 30"
        stroke="var(--color-thread)"
        strokeWidth="1.5"
        strokeDasharray="3 4"
      />
      <circle
        cx="116"
        cy="70"
        r="9"
        fill="var(--color-accent-soft)"
        stroke="var(--color-accent)"
        strokeWidth="1.5"
      />
      <path d="M116 66v8M112 70h8" stroke="var(--color-accent)" strokeWidth="1.5" />
    </svg>
  );
}

/** A graticule with an empty interval: "nothing measured yet". */
export function EmptyChartArt({ className = "h-24 w-36" }: { className?: string }) {
  return (
    <svg viewBox="0 0 144 96" className={className} {...common}>
      {Array.from({ length: 7 }, (_, i) =>
        Array.from({ length: 4 }, (_, j) => (
          <circle
            key={`${i}-${j}`}
            cx={22 + i * 17}
            cy={18 + j * 16}
            r="1"
            fill="var(--color-n-300)"
          />
        )),
      )}
      <path d="M16 78h112" stroke="var(--color-line-strong)" />
      {[0, 1, 2, 3, 4].map((i) => (
        <path key={i} d={`M${22 + i * 25} 78v5`} stroke="var(--color-line-strong)" />
      ))}
      <path d="M58 46h34" stroke="var(--color-accent)" strokeWidth="2" strokeDasharray="2 5" />
      <circle
        cx="75"
        cy="46"
        r="5"
        fill="var(--color-surface)"
        stroke="var(--color-accent)"
        strokeWidth="1.5"
      />
    </svg>
  );
}

/** A thread that leaves the page and ends nowhere: the 404. */
export function LostThreadArt({ className = "h-40 w-64" }: { className?: string }) {
  return (
    <svg viewBox="0 0 256 160" className={className} {...common}>
      <rect
        x="24"
        y="26"
        width="72"
        height="96"
        rx="8"
        fill="var(--color-surface)"
        stroke="var(--color-line-strong)"
      />
      <path
        d="M38 46h40M38 56h44M38 66h28M38 76h38M38 86h24"
        stroke="var(--color-n-300)"
        strokeWidth="3.5"
      />
      <path d="M66 66h8" stroke="var(--color-accent)" strokeWidth="3.5" />
      <path
        d="M76 66c40 0 30 -40 70 -40s30 70 60 66"
        stroke="var(--color-thread)"
        strokeWidth="1.75"
      />
      <path
        d="M206 92c10 -1 14 8 22 10"
        stroke="var(--color-thread)"
        strokeWidth="1.75"
        strokeDasharray="2 6"
      />
      <circle cx="238" cy="104" r="6" stroke="var(--color-n-300)" strokeDasharray="3 3" />
    </svg>
  );
}
