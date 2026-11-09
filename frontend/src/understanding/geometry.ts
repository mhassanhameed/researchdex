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
