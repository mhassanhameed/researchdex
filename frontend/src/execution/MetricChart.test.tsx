import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { MetricSeries } from "@/api/client";
import { MetricChart } from "./MetricChart";

const series = (over: Partial<MetricSeries>): MetricSeries => ({
  label: null,
  name: "final_test_accuracy",
  split: "test",
  steps: [39],
  values: [96.1002767086029],
  nonfinite: 0,
  ...over,
});

describe("MetricChart", () => {
  it("shows one reported value as a number with its step, not a chart", () => {
    render(<MetricChart title="final_test_accuracy" series={[series({})]} />);
    const single = screen.getByTestId("metric-single");
    expect(single).toHaveTextContent("96.1003");
    expect(single).toHaveTextContent("at step 39");
    expect(single.querySelector("[title]")).toHaveAttribute("title", "96.1002767086029");
    expect(screen.getByText("(1 point)")).toBeInTheDocument();
    expect(screen.queryByRole("img")).toBeNull();
  });

  it("names the split when the lone value belongs to one of several", () => {
    const empty = series({ split: "train", steps: [], values: [] });
    render(<MetricChart title="accuracy" series={[empty, series({})]} />);
    expect(screen.getByTestId("metric-single")).toHaveTextContent("at step 39 (test)");
  });
});
