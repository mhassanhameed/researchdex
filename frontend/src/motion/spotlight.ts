/**
 * Cursor-following spotlight for `.spotlight` elements (design v2). One passive pointer listener
 * for the whole document, throttled to animation frames: the element under the pointer gets
 * --mx / --my, and CSS draws the glow. Off for touch and coarse pointers (the CSS only shows the
 * glow on `hover: hover`), and nothing moves under reduced motion (the glow does not follow).
 */
export function installSpotlight(): () => void {
  if (typeof window === "undefined") return () => {};
  const reduced = window.matchMedia?.("(prefers-reduced-motion: reduce)");
  let frame = 0;
  let last: PointerEvent | null = null;
  const apply = () => {
    frame = 0;
    const event = last;
    if (!event || reduced?.matches) return;
    const target = (event.target as Element | null)?.closest?.<HTMLElement>(".spotlight");
    if (!target) return;
    const box = target.getBoundingClientRect();
    target.style.setProperty("--mx", `${event.clientX - box.left}px`);
    target.style.setProperty("--my", `${event.clientY - box.top}px`);
  };
  const onMove = (event: PointerEvent) => {
    if (event.pointerType !== "mouse") return;
    last = event;
    if (!frame) frame = requestAnimationFrame(apply);
  };
  document.addEventListener("pointermove", onMove, { passive: true });
  return () => {
    document.removeEventListener("pointermove", onMove);
    cancelAnimationFrame(frame);
  };
}
