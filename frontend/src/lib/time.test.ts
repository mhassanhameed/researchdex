import { describe, expect, it } from "vitest";
import { timeAgo } from "./time";

const NOW = Date.parse("2026-12-07T12:00:00Z");
const ago = (seconds: number) => timeAgo(new Date(NOW - seconds * 1000).toISOString(), NOW);

describe("timeAgo", () => {
  it("reads as a person would say it", () => {
    expect(ago(10)).toBe("just now");
    expect(ago(5 * 60)).toBe("5 minutes ago");
    expect(ago(3 * 3600)).toBe("3 hours ago");
    expect(ago(26 * 3600)).toBe("yesterday");
  });
  it("is a plain date after a week, and empty for a bad value", () => {
    expect(ago(30 * 86400)).toMatch(/2026/);
    expect(timeAgo("not a date", NOW)).toBe("");
  });
});
