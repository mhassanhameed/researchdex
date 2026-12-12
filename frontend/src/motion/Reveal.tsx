import { useEffect, useRef, useState, type ComponentProps, type ElementType } from "react";
import { cn } from "@/lib/cn";
import { useReducedMotion } from "./useReducedMotion";

/**
 * Fades and lifts its content into place the first time it scrolls into view (landing page).
 * Content is in the document from the start (screen readers and search see it); only its
 * opacity moves. Shown at once under reduced motion or without IntersectionObserver, and when it
 * is already on screen as the page opens (only what scrolls in later fades, so nothing on screen
 * is ever caught half-faded by a reader, a screenshot or an accessibility check).
 */
export function Reveal({
  as: Tag = "div",
  delay = 0,
  className,
  style,
  ...props
}: ComponentProps<"div"> & { as?: ElementType; delay?: number }) {
  const ref = useRef<HTMLElement>(null);
  const reduced = useReducedMotion();
  const [shown, setShown] = useState(false);
  const [instant, setInstant] = useState(false);
  useEffect(() => {
    const el = ref.current;
    if (reduced || !el || typeof IntersectionObserver === "undefined") return;
    let first = true;
    const seen = new IntersectionObserver(
      (entries) => {
        if (entries.some((e) => e.isIntersecting)) {
          if (first) setInstant(true);
          setShown(true);
          seen.disconnect();
        }
        first = false;
      },
      { rootMargin: "0px 0px -8% 0px", threshold: 0.12 },
    );
    seen.observe(el);
    return () => seen.disconnect();
  }, [reduced]);
  const visible = shown || reduced || typeof IntersectionObserver === "undefined";
  return (
    <Tag
      ref={ref}
      data-shown={visible}
      style={{
        ...style,
        transitionDelay: visible && delay && !instant ? `${delay}ms` : undefined,
      }}
      className={cn(
        !instant && "transition-[opacity,transform] duration-700 ease-(--ease-out-expo)",
        !visible && "translate-y-5 opacity-0",
        className,
      )}
      {...props}
    />
  );
}
