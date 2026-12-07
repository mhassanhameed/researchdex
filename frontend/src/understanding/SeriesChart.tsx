import { useEffect, useRef } from "react";
import { LineChart } from "echarts/charts";
import { GridComponent, LegendComponent, TooltipComponent } from "echarts/components";
import { init, use as registerChartParts } from "echarts/core";
import { SVGRenderer } from "echarts/renderers";
import type { DigitisedFigure } from "@/api/client";

registerChartParts([LineChart, GridComponent, LegendComponent, TooltipComponent, SVGRenderer]);

import { CHART_DASHES as DASHES, chartTooltip, useChartColours } from "@/theme/chart";

export function SeriesChart({ figure }: { figure: DigitisedFigure }) {
  const host = useRef<HTMLDivElement>(null);
  // Series colours are checked against the surface in both themes; dashes back up the hue.
  const colours = useChartColours();
  const palette = JSON.stringify(colours);

  useEffect(() => {
    if (!host.current) return;
    const { series: COLOURS, ink: INK, grid: GRID } = colours;
    const chart = init(host.current, undefined, { renderer: "svg" });
    const several = figure.series.length > 1;
    chart.setOption({
      animation: false,
      textStyle: { color: INK, fontSize: 11 },
      grid: { left: 8, right: 16, top: several ? 32 : 12, bottom: 8, containLabel: true },
      legend: several ? { top: 0, itemWidth: 22, textStyle: { color: INK } } : undefined,
      tooltip: { trigger: "axis", confine: true, ...chartTooltip(colours) },
      xAxis: {
        type: "value",
        scale: true,
        axisLine: { lineStyle: { color: GRID } },
        splitLine: { show: false },
      },
      yAxis: {
        type: figure.y_scale === "log" ? "log" : "value",
        scale: true,
        splitLine: { lineStyle: { color: GRID, opacity: 0.6 } },
      },
      series: figure.series.map((series, index) => ({
        name: series.label ?? `Series ${index + 1}`,
        type: "line",
        showSymbol: false,
        color: COLOURS[index % COLOURS.length],
        lineStyle: { width: 2, type: DASHES[index % DASHES.length] },
        data: series.xs.map((x, point) => [x, series.ys[point]]),
      })),
    });
    const observer = new ResizeObserver(() => chart.resize());
    observer.observe(host.current);
    return () => {
      observer.disconnect();
      chart.dispose();
    };
    // `palette` stands for `colours` (a new object every render).
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [figure, palette]);

  return (
    <figure className="grid gap-2">
      <div
        ref={host}
        role="img"
        aria-label={`Digitised curves from ${figure.reference ?? "a figure"}`}
        className="h-56 w-full min-w-0 overflow-hidden"
      />
      <details className="text-sm">
        <summary className="flex min-h-11 cursor-pointer items-center text-accent underline">
          Show the digitised values
        </summary>
        <div className="max-h-64 overflow-auto">
          {figure.series.map((series) => (
            <table key={series.id} className="w-full text-left font-mono text-xs">
              <caption className="py-1 text-left font-sans">{series.label ?? "Series"}</caption>
              <thead>
                <tr>
                  <th scope="col">x</th>
                  <th scope="col">y</th>
                </tr>
              </thead>
              <tbody>
                {series.xs.map((x, point) => (
                  <tr key={`${point}-${x}`}>
                    <td>{x.toPrecision(5)}</td>
                    <td>{series.ys[point]?.toPrecision(5)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          ))}
        </div>
      </details>
    </figure>
  );
}
