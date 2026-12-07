/** Converts a rectangle in PDF points to CSS percentages of the rendered page. */
export function highlightStyle(rect: number[], pageWidth: number, pageHeight: number) {
  const [x0 = 0, y0 = 0, x1 = 0, y1 = 0] = rect;
  return {
    left: `${(x0 / pageWidth) * 100}%`,
    top: `${(y0 / pageHeight) * 100}%`,
    width: `${((x1 - x0) / pageWidth) * 100}%`,
    height: `${((y1 - y0) / pageHeight) * 100}%`,
  };
}

/**
 * The width to draw the page at. The canvas is stretched to its container by CSS, so a small
 * change of width (a scrollbar, a phone's toolbar, a slight rotation of the layout) keeps the
 * drawing it has; only a real change redraws, because redrawing blanks the page for a moment.
 */
export function drawWidth(current: number | undefined, container: number): number | undefined {
  if (container <= 0) return current;
  const next = Math.max(160, Math.round(container / 8) * 8);
  if (current === undefined) return next;
  const ratio = next / current;
  return ratio > 1.25 || ratio < 0.6 ? next : current;
}

/** Device pixels per CSS pixel to draw with: sharp on a phone, within mobile canvas limits. */
export function drawRatio(devicePixelRatio: number, width: number, aspect = 1.42): number {
  const wanted = Math.min(Math.max(devicePixelRatio || 1, 1), 3);
  // iOS refuses a canvas above about 16.7 million pixels and shows it blank.
  const limit = Math.sqrt(12_000_000 / (width * width * aspect));
  return Math.max(1, Math.min(wanted, limit));
}
