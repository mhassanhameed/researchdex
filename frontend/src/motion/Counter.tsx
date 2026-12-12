import { useEffect, useRef, useState } from "react";
import { useReducedMotion } from "./useReducedMotion";

/**
 * A number that counts up to its real value once it scrolls into view (design v2, "living
 * data"). It only ever animates TO the value it is given; screen readers and reduced motion get
 * the final value at once. `format` turns the running number into text (keep it the same
 * function you would use for the static value).
 */
export function Counter({
  value,
  format = (n) => Math.round(n).toLocaleString("en-GB"),
  duration = 900,
  className,
}: {
  value: number;
  format?: (n: number) => string;
  duration?: number;
  className?: string;
}) {
  const reduced = useReducedMotion();
  const ref = useRef<HTMLSpanElement>(null);
  // Null shows the real value. It counts once, the first time it appears; until then (and in
  // print, screenshots, or after a later change of value) the real value is what shows.
  const [shown, setShown] = useState<number | null>(null);
  const played = useRef(false);
  const target = useRef(value);
  useEffect(() => {
    target.current = value;
  }, [value]);

  useEffect(() => {
    const el = ref.current;
    if (played.current || reduced || !el || typeof IntersectionObserver === "undefined") return;
    let frame = 0;
    const seen = new IntersectionObserver(
      (entries) => {
        if (!entries.some((e) => e.isIntersecting)) return;
        seen.disconnect();
        played.current = true;
        const end = target.current;
        if (!Number.isFinite(end)) return;
        const start = performance.now();
        const tick = (now: number) => {
          const t = Math.min(1, (now - start) / duration);
          setShown(t >= 1 ? null : end * (1 - Math.pow(1 - t, 4)));
          if (t < 1) frame = requestAnimationFrame(tick);
        };
        frame = requestAnimationFrame(tick);
      },
      // Start as the number's first line enters, so the switch to 0 is never seen.
      { threshold: 0 },
    );
    seen.observe(el);
    return () => {
      seen.disconnect();
      cancelAnimationFrame(frame);
    };
  }, [duration, reduced]);

  const final = format(value);
  return (
    <span ref={ref} className={className}>
      {/* The real value for assistive tech and copy-paste; the moving one is decoration. */}
      <span className="sr-only">{final}</span>
      <span aria-hidden className="tabular-nums">
        {shown === null ? final : format(shown)}
      </span>
    </span>
  );
}
