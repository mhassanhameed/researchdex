import { useEffect, useRef } from "react";
import { LineChart } from "echarts/charts";
import { GridComponent, LegendComponent, TooltipComponent } from "echarts/components";
import { init, use as registerChartParts } from "echarts/core";
import { SVGRenderer } from "echarts/renderers";
import type { MetricSeries } from "@/api/client";
import { TechnicalDetails } from "@/components/ui/disclosure";
import { CHART_DASHES as DASHES, chartTooltip, useChartColours } from "@/theme/chart";
import { splitLabel } from "./runs";

registerChartParts([LineChart, GridComponent, LegendComponent, TooltipComponent, SVGRenderer]);

/**
 * One metric, its splits as series. NaN and infinities are gaps, and their count is shown.
 * The horizontal axis is the step the run logged each value at: the harness records a step
 * number and nothing about what a step is, so it is never called an epoch here.
 */
export function MetricChart({ title, series }: { title: string; series: MetricSeries[] }) {
  const host = useRef<HTMLDivElement>(null);
  const chart = useRef<ReturnType<typeof init> | null>(null);
  const points = series.reduce((total, item) => total + item.steps.length, 0);
  // One reported value is a number, not a chart with a lone dot on invented axes.
  const only = points === 1 ? series.find((item) => item.steps.length === 1) : undefined;
  const single = only !== undefined && Number.isFinite(only.values[0]);
  // Same palette as the figure charts, from the theme's tokens; dashes back up the hue.
  const colours = useChartColours();
  const palette = JSON.stringify(colours);

  useEffect(() => {
    if (!host.current) return;
    const instance = init(host.current, undefined, { renderer: "svg" });
    chart.current = instance;
    const observer = new ResizeObserver(() => instance.resize());
    observer.observe(host.current);
    return () => {
      observer.disconnect();
      instance.dispose();
      chart.current = null;
    };
  }, [single]);

  useEffect(() => {
    const several = series.length > 1;
    const { series: COLOURS, ink: INK, grid: GRID } = colours;
    chart.current?.setOption(
      {
        animation: false,
        textStyle: { color: INK, fontSize: 11 },
        grid: { left: 8, right: 16, top: several ? 32 : 12, bottom: 26, containLabel: true },
        legend: several ? { top: 0, itemWidth: 22, textStyle: { color: INK } } : undefined,
        tooltip: { trigger: "axis", confine: true, ...chartTooltip(colours) },
        xAxis: {
          type: "value",
          scale: true,
          minInterval: 1,
          name: "Step",
          nameLocation: "middle",
          nameGap: 26,
          nameTextStyle: { color: INK },
          axisLine: { lineStyle: { color: GRID } },
          splitLine: { lineStyle: { color: GRID } },
        },
        yAxis: { type: "value", scale: true, splitLine: { lineStyle: { color: GRID } } },
        series: series.map((item, index) => ({
          name: splitLabel(item.split),
          type: "line",
          showSymbol: item.steps.length < 3,
          connectNulls: false,
          color: COLOURS[index % COLOURS.length],
          lineStyle: { width: 2, type: DASHES[index % DASHES.length] },
          data: item.steps.map((step, point) => [step, item.values[point] ?? null]),
        })),
      },
      true,
    );
    // `palette` stands for `colours` (a new object every render).
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [series, single, palette]);

  const nonfinite = series.reduce((total, item) => total + item.nonfinite, 0);
  return (
    <figure className="grid min-w-0 gap-1 overflow-hidden" data-testid="metric-chart">
      <figcaption className="text-sm font-semibold">
        {title}{" "}
        <span className="font-normal text-muted">
          ({points} {points === 1 ? "point" : "points"})
        </span>
      </figcaption>
      {single ? (
        <p className="py-2" data-testid="metric-single">
          {/* Six significant digits to read; the exact value is in the title. */}
          <span className="text-2xl font-semibold tabular" title={String(only.values[0])}>
            {Number(Number(only.values[0]).toPrecision(6))}
          </span>{" "}
          <span className="text-sm text-muted">
            at step {only.steps[0]}
            {series.length > 1 ? ` (${splitLabel(only.split).toLowerCase()})` : ""}
          </span>
        </p>
      ) : (
        <div
          ref={host}
          role="img"
          aria-label={`${title} at each step the run logged`}
          className="h-52 w-full min-w-0 overflow-hidden"
        />
      )}
      {nonfinite ? (
        <p className="text-sm text-muted">
          {nonfinite} {nonfinite === 1 ? "value was" : "values were"} not a number; shown as gaps.
        </p>
      ) : null}
      <TechnicalDetails>
        {series.map((item) => (
          <span key={`${item.name}|${item.split}`}>
            logged as {item.name} (split: {item.split})
          </span>
        ))}
      </TechnicalDetails>
    </figure>
  );
}
