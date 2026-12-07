import { token, useTheme } from "./theme";

export interface ChartColours {
  series: string[];
  ink: string;
  grid: string;
  surface: string;
  line: string;
  text: string;
}

/** The chart palette for the current theme, read from the design tokens. */
export function chartColours(): ChartColours {
  return {
    series: [token("--color-chart-1"), token("--color-chart-2"), token("--color-chart-3")],
    ink: token("--color-chart-ink"),
    grid: token("--color-chart-grid"),
    surface: token("--color-surface"),
    line: token("--color-line-strong"),
    text: token("--color-ink"),
  };
}

/** Re-renders the caller when the theme changes and returns the palette to draw with. */
export function useChartColours(): ChartColours {
  useTheme((state) => state.resolved);
  return chartColours();
}

/** The tooltip, styled from tokens (echarts' default is a white box in both themes). */
export function chartTooltip(colours: ChartColours) {
  return {
    backgroundColor: colours.surface,
    borderColor: colours.line,
    textStyle: { color: colours.text, fontSize: 12 },
  };
}

export const CHART_DASHES = ["solid", "dashed", "dotted"] as const;
