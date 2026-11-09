import { render, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { StudyEvent } from "@/live/eventReducer";
import { Timeline } from "./Timeline";

const base = {
  schema_version: "0.5.0",
  run_id: "00000000-0000-0000-0000-000000000001",
  paper_id: null,
  agent: "orchestrator",
  ts: "2026-11-09T00:00:00Z",
} as const;

const transition: StudyEvent = {
  ...base,
  seq: 1,
  type: "study.transitioned",
  payload: { from_status: "CREATED", to_status: "INGESTING", revision_number: null, fake: true },
};
const classified: StudyEvent = {
  ...base,
  seq: 2,
  type: "study.classified",
  payload: {
    classification: "INCONCLUSIVE",
    reasons: ["fake pipeline: no paper analysed, no experiment executed"],
    revision_number: 2,
    fake: true,
  },
};

describe("Timeline", () => {
  it("shows an empty state", () => {
    render(<Timeline events={[]} />);
    expect(screen.getByText(/no events yet/i)).toBeInTheDocument();
  });

  it("shows backend labels and reasons verbatim", () => {
    render(<Timeline events={[transition, classified]} />);
    const list = within(screen.getByRole("list", { name: "Study timeline" }));
    expect(list.getByText("INGESTING")).toBeInTheDocument();
    expect(list.getByText("INCONCLUSIVE")).toBeInTheDocument();
    expect(
      list.getByText("fake pipeline: no paper analysed, no experiment executed"),
    ).toBeInTheDocument();
  });

  it("renders payload text as text, never as HTML", () => {
    const hostile: StudyEvent = {
      ...classified,
      payload: { ...classified.payload, reasons: ["<img src=x onerror=alert(1)>"] },
    };
    const { container } = render(<Timeline events={[hostile]} />);
    expect(container.querySelector("img")).toBeNull();
    expect(screen.getByText("<img src=x onerror=alert(1)>")).toBeInTheDocument();
  });
});
