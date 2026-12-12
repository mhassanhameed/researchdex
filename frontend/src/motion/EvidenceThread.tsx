import { useEffect, useState, type RefObject } from "react";
import { cn } from "@/lib/cn";

interface Point {
  x: number;
  y: number;
}

/**
 * The evidence thread (design v2 signature): a thin luminous curve from a claim to the place on
 * the page it came from. Draws itself when it appears (a static line under reduced motion).
 * Purely decorative: the link it illustrates is always a real, labelled link or quote too.
 *
 * Place it inside `container` (position: relative). `from` and `to` are elements inside it; the
 * thread leaves `from` at its `fromSide` and arrives at `to`'s `toSide`.
 */
export function EvidenceThread({
  container,
  from,
  to,
  fromSide = "right",
  toSide = "left",
  show = true,
  redrawKey,
  track = false,
  className,
}: {
  container: RefObject<HTMLElement | null>;
  from: RefObject<HTMLElement | null>;
  to: RefObject<HTMLElement | null>;
  fromSide?: "right" | "left" | "bottom" | "top";
  toSide?: "right" | "left" | "bottom" | "top";
  show?: boolean;
  /** Change it to draw the thread again (a new claim was selected). */
  redrawKey?: string | number;
  /** Follow page scrolling (one end is sticky); hide while the start is off screen. */
  track?: boolean;
  className?: string;
}) {
  const [path, setPath] = useState<{ d: string; a: Point; b: Point } | null>(null);

  // A passive effect: the container is usually this component's parent, whose ref is attached
  // only after the children's layout effects have run.
  useEffect(() => {
    const box = container.current;
    if (!show || !box) return;
    const anchor = (el: HTMLElement, side: string, origin: DOMRect): Point => {
      const r = el.getBoundingClientRect();
      const x =
        side === "right" ? r.right : side === "left" ? r.left : r.left + Math.min(r.width / 2, 48);
      const y = side === "bottom" ? r.bottom : side === "top" ? r.top : r.top + r.height / 2;
      return { x: x - origin.left, y: y - origin.top };
    };
    const measure = () => {
      const a = from.current;
      const b = to.current;
      if (!a || !b || !container.current) return setPath(null);
      const origin = container.current.getBoundingClientRect();
      if (track) {
        const r = a.getBoundingClientRect();
        if (r.bottom < 64 || r.top > window.innerHeight) return setPath(null);
      }
      const p = anchor(a, fromSide, origin);
      const q = anchor(b, toSide, origin);
      const horizontal = fromSide === "left" || fromSide === "right";
      const bend = horizontal ? Math.max(40, Math.abs(q.x - p.x) * 0.5) : 0;
      const vBend = horizontal ? 0 : Math.max(30, Math.abs(q.y - p.y) * 0.5);
      const sx = fromSide === "left" ? -1 : 1;
      const tx = toSide === "right" ? 1 : -1;
      const sy = fromSide === "top" ? -1 : 1;
      const ty = toSide === "bottom" ? 1 : -1;
      const d = horizontal
        ? `M ${p.x} ${p.y} C ${p.x + sx * bend} ${p.y}, ${q.x + tx * bend} ${q.y}, ${q.x} ${q.y}`
        : `M ${p.x} ${p.y} C ${p.x} ${p.y + sy * vBend}, ${q.x} ${q.y + ty * vBend}, ${q.x} ${q.y}`;
      setPath({ d, a: p, b: q });
    };
    const first = requestAnimationFrame(measure);
    const resize = typeof ResizeObserver === "undefined" ? null : new ResizeObserver(measure);
    resize?.observe(box);
    if (from.current) resize?.observe(from.current);
    if (to.current) resize?.observe(to.current);
    let pending = 0;
    const onScroll = () => {
      cancelAnimationFrame(pending);
      pending = requestAnimationFrame(measure);
    };
    if (track) window.addEventListener("scroll", onScroll, { passive: true });
    return () => {
      cancelAnimationFrame(first);
      cancelAnimationFrame(pending);
      resize?.disconnect();
      if (track) window.removeEventListener("scroll", onScroll);
    };
  }, [container, from, to, fromSide, toSide, show, redrawKey, track]);

  if (!path || !show) return null;
  return (
    <svg
      aria-hidden
      className={cn(
        "pointer-events-none absolute inset-0 z-10 size-full overflow-visible",
        className,
      )}
    >
      <path
        key={`${redrawKey ?? ""}-glow`}
        d={path.d}
        pathLength={1}
        fill="none"
        stroke="var(--color-thread)"
        strokeOpacity={0.35}
        strokeWidth={5}
        strokeLinecap="round"
        className="animate-draw [stroke-dasharray:1] blur-[3px]"
      />
      <path
        key={`${redrawKey ?? ""}-line`}
        d={path.d}
        pathLength={1}
        fill="none"
        stroke="var(--color-thread)"
        strokeWidth={1.5}
        strokeLinecap="round"
        className="animate-draw [stroke-dasharray:1]"
      />
      <circle cx={path.a.x} cy={path.a.y} r={3} fill="var(--color-thread)" />
      <circle
        cx={path.b.x}
        cy={path.b.y}
        r={3.5}
        fill="var(--color-surface)"
        stroke="var(--color-thread)"
        strokeWidth={1.5}
      />
    </svg>
  );
}
