import { render, screen } from "@testing-library/react";
import type { PosteriorParameter } from "@/api/client";
import { IntervalGraphic } from "./MissingTab";

const base = {
  path: "optimizer.learning_rate",
  name: "learning_rate",
  prior: { kind: "log_uniform", low: 1e-5, high: 0.1 },
  ledger_value: 0.001,
  median: 8.18e-5,
  q05: 7.84e-5,
  q25: 8.0e-5,
  q75: 8.3e-5,
  q95: 8.53e-5,
} as unknown as PosteriorParameter;

describe("IntervalGraphic", () => {
  it("draws the estimate inside the searched range, with the earlier value marked", () => {
    render(<IntervalGraphic p={base} reliable />);
    expect(screen.getByTestId("interval-graphic")).toHaveTextContent(
      /1\.00e-5.*earlier runs.*log scale.*0\.1/,
    );
  });

  it("draws nothing without an estimate or for a category", () => {
    const { container } = render(
      <>
        <IntervalGraphic p={{ ...base, median: null } as PosteriorParameter} reliable />
        <IntervalGraphic
          p={{ ...base, prior: { kind: "categorical", categories: ["a"] } } as PosteriorParameter}
          reliable
        />
      </>,
    );
    expect(container).toBeEmptyDOMElement();
  });
});
