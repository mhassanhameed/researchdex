import type { VerdictView } from "@/api/client";
import { sentenceCase, useExperimentName } from "@/copy/experiments";
import {
  fmtNumber,
  orderingStats,
  paperArms,
  scalarStats,
  unitsFor,
  type ScalarStats,
} from "@/copy/sentences";

function niceStep(span: number, count: number): number {
  const raw = span / Math.max(1, count);
  const power = 10 ** Math.floor(Math.log10(raw));
  const unit = raw / power;
  return (unit >= 5 ? 10 : unit >= 2 ? 5 : unit >= 1 ? 2 : 1) * power;
}

export function ticks(lo: number, hi: number, count = 5): number[] {
  const step = niceStep(hi - lo, count);
  const out: number[] = [];
  for (let v = Math.ceil(lo / step) * step; v <= hi + step * 1e-9; v += step) {
    out.push(Number(v.toPrecision(12)));
  }
  return out;
}

/**
 * The limits a metric cannot pass: an accuracy or error rate lives between 0 and 100% (0 and 1
 * as a fraction). Other metrics have none. The scale is the engine's own (see `unitsFor`).
 */
export function bounds(s: ScalarStats): [number, number] | null {
  if (s.family !== "accuracy" && s.family !== "error") return null;
  return [0, s.tauApprox >= 0.1 ? 100 : 1];
}

/**
 * The domain shows the paper value, both bands and our whole interval, with a margin, but
 * never runs past what the metric can be: a band or interval that crosses 100% (or 0) is cut at
 * that edge. The paper's value and our mean are always inside it.
 */
export function domain(s: ScalarStats): [number, number] {
  const values = [
    s.paper - s.tauApprox,
    s.paper + s.tauApprox,
    s.paper + s.ciLow,
    s.paper + s.ciHigh,
    s.mean,
  ];
  const lo = Math.min(...values);
  const hi = Math.max(...values);
  const pad = (hi - lo || Math.abs(s.paper) || 1) * 0.08;
  const limit = bounds(s);
  // A paper value or mean outside the limits means the metric is not a bounded rate after all
  // (a word error rate above 100%, or bad data): nothing is cut.
  if (!limit || [s.paper, s.mean].some((v) => v < limit[0] || v > limit[1])) {
    return [lo - pad, hi + pad];
  }
  return [Math.max(lo - pad, limit[0]), Math.min(hi + pad, limit[1])];
}

/**
 * What the axis cut off, in words. A band and an interval that both end at the edge look alike
 * in the picture whatever lies beyond it, so the caption says how far each really goes.
 */
export function cutNotes(s: ScalarStats, value: (v: number) => string): string[] {
  const [lo, hi] = domain(s);
  const notes: string[] = [];
  for (const [edge, sign] of [
    [hi, 1],
    [lo, -1],
  ] as const) {
    const past = (v: number) => (sign > 0 ? v > edge : v < edge);
    const interval = s.paper + (sign > 0 ? s.ciHigh : s.ciLow);
    const close = s.paper + sign * s.tauApprox;
    const tight = s.paper + sign * s.tauStrict;
    const parts = [
      past(interval) ? `the likely range continues to ${value(interval)}` : null,
      past(close) ? `the close-match range to ${value(close)}` : null,
      past(tight) ? `the tight-match range to ${value(tight)}` : null,
    ].filter((part) => part !== null);
    if (parts.length) notes.push(`Cut at ${value(edge)}: ${parts.join(", ")}.`);
  }
  return notes;
}

/**
 * Paper value, our mean with its interval, and the tolerance bands, on one labelled axis in the
 * metric's own units. The same numbers are in the sentence above it and in the aria-label.
 */
export function ScalarVisual({ stats }: { stats: Record<string, unknown> }) {
  const s = scalarStats(stats);
  if (!s) return null;
  const u = unitsFor(s);
  const [lo, hi] = domain(s);
  // Positions are cut at the axis ends: nothing is drawn beyond what the metric can be.
  const x = (v: number) => Math.min(100, Math.max(0, ((v - lo) / (hi - lo)) * 100));
  const pct = (v: number) => `${x(v)}%`;
  const band = (tau: number) => ({
    left: pct(s.paper - tau),
    width: `max(4px, ${Math.max(0, x(s.paper + tau) - x(s.paper - tau))}%)`,
  });
  const ciLo = s.paper + s.ciLow;
  const ciHi = s.paper + s.ciHigh;
  const level = Math.round(s.level * 100);
  const label =
    `Paper ${u.value(s.paper)}; ours ${u.value(s.mean)} on average, ${level}% interval ` +
    `${u.value(ciLo)} to ${u.value(ciHi)}; close-match range ${u.value(s.paper - s.tauApprox)} to ` +
    `${u.value(s.paper + s.tauApprox)}.`;
  const cuts = cutNotes(s, u.value);
  const paperLeft = x(s.paper);
  const meanLeft = x(s.mean);
  const align = (left: number) =>
    left > 80 ? "-translate-x-full" : left < 20 ? "" : "-translate-x-1/2";
  // A tick label at either end stays inside the axis instead of wrapping against its edge.
  const tickAlign = (left: number) =>
    left > 92 ? "-translate-x-full" : left < 8 ? "" : "-translate-x-1/2";
  const tickMark = (left: number) => (left > 92 ? "ml-auto" : left < 8 ? "" : "mx-auto");
  return (
    <figure className="grid gap-2" data-testid="verdict-visual">
      <div role="img" aria-label={label} className="relative px-1 pt-6 pb-7">
        {/* paper label above */}
        <span
          className={`absolute top-0 text-xs font-medium whitespace-nowrap text-ink ${align(paperLeft)}`}
          style={{ left: pct(s.paper) }}
        >
          Paper {u.value(s.paper)}
        </span>
        <div className="relative h-10 rounded-md bg-n-50">
          <div
            className="absolute inset-y-0 bg-success-bg ring-1 ring-success-line ring-inset"
            style={band(s.tauApprox)}
          />
          <div className="absolute inset-y-1.5 bg-band-strict" style={band(s.tauStrict)} />
          <div
            className="absolute inset-y-0 w-0.5 -translate-x-1/2 bg-ink"
            style={{ left: pct(s.paper) }}
          />
          {/* our interval */}
          <div
            className="absolute top-1/2 h-1.5 -translate-y-1/2 rounded-full bg-accent"
            style={{ left: pct(ciLo), width: `max(2px, ${Math.max(0, x(ciHi) - x(ciLo))}%)` }}
          />
          {/* An end cap only where the interval really ends: a cut end is left open. */}
          {ciLo >= lo ? (
            <div
              className="absolute top-1/2 h-4 w-0.5 -translate-y-1/2 bg-accent"
              style={{ left: pct(ciLo) }}
            />
          ) : null}
          {ciHi <= hi ? (
            <div
              className="absolute top-1/2 h-4 w-0.5 -translate-y-1/2 bg-accent"
              style={{ left: pct(ciHi) }}
            />
          ) : null}
          <div
            className="absolute top-1/2 size-3 -translate-x-1/2 -translate-y-1/2 rounded-full border-2 border-surface bg-accent shadow-sm"
            style={{ left: pct(s.mean) }}
          />
        </div>
        <span
          className={`absolute bottom-0 text-xs font-medium whitespace-nowrap text-accent ${align(meanLeft)}`}
          style={{ left: pct(s.mean) }}
        >
          Ours {u.value(s.mean)}
        </span>
      </div>
      <div className="relative h-5 border-t border-line-strong" aria-hidden>
        {ticks(lo, hi).map((t) => (
          <span
            key={t}
            className={`absolute top-0 text-[11px] whitespace-nowrap text-faint tabular ${tickAlign(x(t))}`}
            style={{ left: pct(t) }}
          >
            <span className={`block h-1.5 w-px bg-line-strong ${tickMark(x(t))}`} />
            {u.value(t)}
          </span>
        ))}
      </div>
      <figcaption className="flex flex-wrap gap-x-4 gap-y-1 pt-1 text-xs text-muted">
        <span className="inline-flex items-center gap-1.5">
          <span className="size-2.5 rounded-sm bg-success-bg ring-1 ring-success-line" />
          Close match ({u.range(s.tauApprox).replace(" range", "")})
        </span>
        <span className="inline-flex items-center gap-1.5">
          <span className="size-2.5 rounded-sm bg-band-strict" />
          Tight match ({u.range(s.tauStrict).replace(" range", "")})
        </span>
        <span className="inline-flex items-center gap-1.5">
          <span className="h-1.5 w-4 rounded-full bg-accent" />
          Likely range of the difference, drawn around our average ({level}%; includes the paper's
          own spread)
        </span>
        {cuts.map((note) => (
          <span key={note} className="basis-full" data-testid="axis-cut">
            {note}
          </span>
        ))}
      </figcaption>
    </figure>
  );
}

/** The paper's values and ours for each side of a comparison, as paired bars. */
export function OrderingVisual({
  verdict,
  compact = false,
}: {
  verdict: VerdictView;
  compact?: boolean;
}) {
  const name = useExperimentName();
  const s = orderingStats(verdict.stats);
  if (!s) return null;
  const paper = paperArms(verdict.notes);
  const arms = [s.better, s.worse];
  const ours: Record<string, number | null> = { [s.better]: s.meanBetter, [s.worse]: s.meanWorse };
  const values = arms
    .flatMap((a) => [paper[a], ours[a]])
    .filter((v): v is number => typeof v === "number");
  if (!values.length) return null;
  const max = Math.max(...values, 0) * 1.08 || 1;
  const min = Math.min(0, ...values);
  const w = (v: number) => `${((v - min) / (max - min)) * 100}%`;
  return (
    <figure className="grid gap-2" data-testid="ordering-visual">
      <div
        className="grid gap-2.5"
        role="img"
        aria-label={arms
          .map((a) => `${name(a)}: paper ${paper[a] ?? "not given"}, ours ${ours[a] ?? "not run"}`)
          .join("; ")}
      >
        {arms.map((arm) => (
          <div
            key={arm}
            className="grid grid-cols-[minmax(4.5rem,auto)_minmax(0,1fr)] items-center gap-x-3 gap-y-1"
          >
            <span className="text-xs font-medium text-ink-soft">{sentenceCase(name(arm))}</span>
            <div className="grid gap-1">
              {typeof paper[arm] === "number" ? (
                <div className="grid grid-cols-[minmax(0,1fr)_3.5rem] items-center gap-2">
                  <div className="h-2.5 rounded-sm bg-n-400" style={{ width: w(paper[arm]) }} />
                  <span className="text-[11px] whitespace-nowrap text-muted tabular">
                    {fmtNumber(paper[arm], 4)}
                  </span>
                </div>
              ) : null}
              {!compact && typeof ours[arm] === "number" ? (
                <div className="grid grid-cols-[minmax(0,1fr)_3.5rem] items-center gap-2">
                  <div
                    className="h-2.5 rounded-sm bg-accent"
                    style={{ width: w(ours[arm] ?? 0) }}
                  />
                  <span className="text-[11px] whitespace-nowrap text-muted tabular">
                    {fmtNumber(ours[arm] ?? 0, 4)}
                  </span>
                </div>
              ) : null}
            </div>
          </div>
        ))}
      </div>
      <figcaption className="flex gap-4 text-xs text-muted">
        <span className="inline-flex items-center gap-1.5">
          <span className="size-2.5 rounded-sm bg-n-400" />
          Paper
        </span>
        {compact ? null : (
          <span className="inline-flex items-center gap-1.5">
            <span className="size-2.5 rounded-sm bg-accent" />
            Our runs (average)
          </span>
        )}
      </figcaption>
    </figure>
  );
}
