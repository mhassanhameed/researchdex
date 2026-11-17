import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, render } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { useCoalescedInvalidate } from "./useCoalescedInvalidate";

function Probe({ version }: { version: unknown }) {
  useCoalescedInvalidate(["study", "s1", "execution"], version);
  return null;
}

function mount(first: unknown) {
  const client = new QueryClient();
  const invalidate = vi.spyOn(client, "invalidateQueries").mockResolvedValue();
  const view = render(
    <QueryClientProvider client={client}>
      <Probe version={first} />
    </QueryClientProvider>,
  );
  const step = (version: unknown) =>
    view.rerender(
      <QueryClientProvider client={client}>
        <Probe version={version} />
      </QueryClientProvider>,
    );
  return { invalidate, step };
}

beforeEach(() => vi.useFakeTimers());
afterEach(() => vi.useRealTimers());

describe("useCoalescedInvalidate", () => {
  it("turns a replay of 230 events into one refetch, not 230", () => {
    const { invalidate, step } = mount(0);
    for (let version = 1; version <= 230; version += 1) {
      step(version);
      act(() => vi.advanceTimersByTime(1)); // each WebSocket message is its own task
    }
    expect(invalidate).not.toHaveBeenCalled();
    act(() => vi.advanceTimersByTime(600));
    expect(invalidate).toHaveBeenCalledTimes(1);
    expect(invalidate).toHaveBeenCalledWith(
      { queryKey: ["study", "s1", "execution"] },
      { cancelRefetch: false },
    );
  });

  it("refetches a single live event shortly after it arrives", () => {
    const { invalidate, step } = mount(5);
    act(() => vi.advanceTimersByTime(10_000));
    expect(invalidate).not.toHaveBeenCalled(); // the fetch on mount covers what was there
    step(6);
    act(() => vi.advanceTimersByTime(500));
    expect(invalidate).toHaveBeenCalledTimes(1);
  });

  it("still refetches while events keep arriving (at most every 3 s)", () => {
    const { invalidate, step } = mount(0);
    for (let version = 1; version <= 40; version += 1) {
      step(version);
      act(() => vi.advanceTimersByTime(200)); // faster than the quiet period, for 8 s
    }
    expect(invalidate.mock.calls.length).toBeGreaterThanOrEqual(2);
    expect(invalidate.mock.calls.length).toBeLessThanOrEqual(3);
  });

  it("does nothing when a burst ends on the status the page loaded with", () => {
    const { invalidate, step } = mount("CLASSIFIED");
    for (const status of ["UPLOADED", "EXECUTING", "INFERRING", "CLASSIFIED"]) step(status);
    act(() => vi.advanceTimersByTime(1000));
    expect(invalidate).not.toHaveBeenCalled();
  });
});
