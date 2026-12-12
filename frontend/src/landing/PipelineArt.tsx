/**
 * The landing hero's illustration (original, abstract): a page whose highlighted line is
 * threaded through the six things ResearchDex does to it, ending in a comparison plate.
 * An illustration, not data: it shows no numbers and no result. The light travelling along the
 * thread is decorative and stops under reduced motion (every stage is then shown lit).
 */
const STAGES = [
  "Read the PDF in a sandbox",
  "Check every quote against its page",
  "Label where each setting comes from",
  "Write the code and check it runs",
  "Run seeded experiments, no network",
  "Compare with statistics, in plain words",
];

export function PipelineArt({ className }: { className?: string }) {
  const top = 150;
  const step = 58;
  const x = 128;
  const last = top + step * (STAGES.length - 1);
  return (
    <svg
      viewBox="0 0 520 640"
      role="img"
      aria-label="Illustration: a paper's highlighted sentence is threaded through reading, quote checks, labelled settings, code, sandboxed runs and a statistical comparison."
      className={className}
    >
      <defs>
        <linearGradient id="pa-thread" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stopColor="var(--color-accent)" />
          <stop offset="0.6" stopColor="var(--color-accent-2)" />
          <stop offset="1" stopColor="var(--color-accent-3)" />
        </linearGradient>
        <filter id="pa-glow" x="-50%" y="-50%" width="200%" height="200%">
          <feGaussianBlur stdDeviation="4" />
        </filter>
        <pattern id="pa-dots" width="20" height="20" patternUnits="userSpaceOnUse">
          <circle cx="10" cy="10" r="1" fill="var(--color-grid-dot)" />
        </pattern>
      </defs>

      <rect x="0" y="0" width="520" height="640" rx="20" fill="url(#pa-dots)" />

      {/* the sample page */}
      <g className="pa-page">
        <rect
          x="40"
          y="24"
          width="176"
          height="96"
          rx="10"
          fill="var(--color-surface)"
          stroke="var(--color-line-strong)"
        />
        {[44, 58, 72, 86, 100].map((y, i) => (
          <rect
            key={y}
            x="56"
            y={y}
            width={[120, 136, 96, 128, 70][i]}
            height="5"
            rx="2.5"
            fill={i === 2 ? "var(--color-accent)" : "var(--color-n-200)"}
            opacity={i === 2 ? 0.9 : 1}
          />
        ))}
        <text x="232" y="48" className="pa-caption">
          Sample paper, page 2
        </text>
      </g>

      {/* the thread: from the highlighted line down through the stages */}
      <path
        d={`M 152 74 C 200 74, ${x} 104, ${x} ${top}`}
        fill="none"
        stroke="url(#pa-thread)"
        strokeWidth="1.75"
      />
      <line x1={x} x2={x} y1={top} y2={last + 70} stroke="url(#pa-thread)" strokeWidth="1.75" />
      <line
        x1={x}
        x2={x}
        y1={top}
        y2={last + 70}
        stroke="url(#pa-thread)"
        strokeWidth="6"
        opacity="0.35"
        filter="url(#pa-glow)"
      />
      {/* travelling light (decorative) */}
      <line
        x1={x}
        x2={x}
        y1={top - 40}
        y2={last + 70}
        stroke="white"
        strokeWidth="2"
        strokeLinecap="round"
        strokeDasharray="10 338"
        className="pa-travel"
        opacity="0.9"
      />

      {STAGES.map((label, i) => {
        const y = top + i * step;
        return (
          <g key={label} className="pa-stage" style={{ animationDelay: `${i * 0.55}s` }}>
            <rect
              x={x - 13}
              y={y - 13}
              width="26"
              height="26"
              rx="8"
              fill="var(--color-surface)"
              stroke="var(--color-accent)"
              strokeWidth="1.5"
            />
            <circle cx={x} cy={y} r="4" fill="var(--color-accent)" className="pa-core" />
            <text x={x + 30} y={y + 5} className="pa-label">
              {label}
            </text>
          </g>
        );
      })}

      {/* the comparison plate: an interval against a band, no numbers */}
      <g transform={`translate(40 ${last + 70})`}>
        <rect
          width="440"
          height="104"
          rx="14"
          fill="var(--color-surface)"
          stroke="var(--color-line-strong)"
        />
        <text x="20" y="30" className="pa-caption">
          The paper&apos;s value against our runs
        </text>
        <rect x="186" y="44" width="64" height="40" rx="4" fill="var(--color-success-bg)" />
        <line x1="40" x2="400" y1="84" y2="84" stroke="var(--color-line-strong)" />
        {[40, 130, 220, 310, 400].map((t) => (
          <line key={t} x1={t} x2={t} y1="84" y2="90" stroke="var(--color-n-300)" />
        ))}
        <line
          x1="216"
          x2="216"
          y1="40"
          y2="84"
          stroke="var(--color-ink)"
          strokeWidth="1.5"
          strokeDasharray="4 3"
        />
        <line
          x1="196"
          x2="256"
          y1="64"
          y2="64"
          stroke="var(--color-accent)"
          strokeWidth="3"
          strokeLinecap="round"
        />
        <circle cx="226" cy="64" r="6" fill="var(--color-accent)" />
      </g>
    </svg>
  );
}
