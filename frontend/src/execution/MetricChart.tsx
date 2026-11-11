import { useEffect, useRef } from "react";
import { LineChart } from "echarts/charts";
import { GridComponent, LegendComponent, TooltipComponent } from "echarts/components";
import { init, use as registerChartParts } from "echarts/core";
import { SVGRenderer } from "echarts/renderers";
import type { MetricSeries } from "@/api/client";

registerChartParts([LineChart, GridComponent, LegendComponent, TooltipComponent, SVGRenderer]);

// Same validated palette as the figure charts; dashes back up the hue.
const COLOURS = ["#1f6fb2", "#c2571a", "#6b4fa0"];
const DASHES = ["solid", "dashed", "dotted"] as const;
const INK = "#5a676d";
const GRID = "#dcd8cc";

/** One metric, its splits as series. NaN and infinities are gaps, and their count is shown. */
export function MetricChart({ title, series }: { title: string; series: MetricSeries[] }) {
  const host = useRef<HTMLDivElement>(null);
  const chart = useRef<ReturnType<typeof init> | null>(null);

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
  }, []);

  useEffect(() => {
    const several = series.length > 1;
    chart.current?.setOption(
      {
        animation: false,
        textStyle: { color: INK, fontSize: 11 },
        grid: { left: 8, right: 16, top: several ? 32 : 12, bottom: 8, containLabel: true },
        legend: several ? { top: 0, itemWidth: 22, textStyle: { color: INK } } : undefined,
        tooltip: { trigger: "axis", confine: true },
        xAxis: { type: "value", scale: true, axisLine: { lineStyle: { color: GRID } } },
        yAxis: { type: "value", scale: true, splitLine: { lineStyle: { color: GRID } } },
        series: series.map((item, index) => ({
          name: item.split,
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
  }, [series]);

  const nonfinite = series.reduce((total, item) => total + item.nonfinite, 0);
  const points = series.reduce((total, item) => total + item.steps.length, 0);
  return (
    <figure className="grid gap-1" data-testid="metric-chart">
      <figcaption className="text-sm font-semibold">
        {title} <span className="font-normal text-muted">({points} points)</span>
      </figcaption>
      <div
        ref={host}
        role="img"
        aria-label={`Values of ${title} by step`}
        className="h-52 w-full"
      />
      {nonfinite ? (
        <p className="text-sm text-muted">{nonfinite} non-finite value(s) are shown as gaps.</p>
      ) : null}
    </figure>
  );
}
