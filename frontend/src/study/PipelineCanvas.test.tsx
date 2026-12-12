import { fireEvent, render, screen } from "@testing-library/react";
import fixture from "@/live/__fixtures__/cc1-events.json";
import type { StudyEvent } from "@/live/eventReducer";
import { PipelineCanvas } from "./PipelineCanvas";

const events = (
  Array.isArray(fixture) ? fixture : (fixture as { body: unknown }).body
) as StudyEvent[];

describe("PipelineCanvas", () => {
  it("opens a stage's details and states each stage in words", () => {
    const go = vi.fn();
    render(<PipelineCanvas events={events} status="CLASSIFIED" go={go} />);
    const runs = screen.getByTestId("stage-runs");
    expect(runs).toHaveAttribute("data-state", "done");
    expect(runs).toHaveAccessibleName(/Sandbox runs: Done.*10 of 10 runs finished.*Open Results/);
    fireEvent.click(runs);
    expect(go).toHaveBeenCalledWith("results", { anchor: "runs" });
    expect(screen.getByText("11 of 11 stages done.")).toBeInTheDocument();
  });

  it("shows nothing as done before its events arrive", () => {
    render(<PipelineCanvas events={[]} status="CREATED" go={vi.fn()} />);
    expect(screen.getByTestId("stage-read")).toHaveAttribute("data-state", "running");
    expect(screen.getByTestId("stage-compare")).toHaveAttribute("data-state", "upcoming");
    expect(screen.getByTestId("pipeline-live")).toHaveTextContent(/Live|Recorded/);
  });
});
