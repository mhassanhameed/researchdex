import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import { ApiError, fieldError, formError, MIN_PASSWORD_LENGTH } from "./client";
import { fieldErrorsFrom } from "./fieldErrors";

function detail(field: string, type: string, msg: string, ctx?: object) {
  return { loc: ["body", field], type, msg, ...(ctx ? { ctx } : {}) };
}

describe("fieldErrorsFrom", () => {
  it("explains a too-short password using the server's limit", () => {
    const details = [
      detail("password", "string_too_short", "String should have at least 12 characters", {
        min_length: 12,
      }),
    ];
    expect(fieldErrorsFrom(details)).toEqual({ password: "Must be at least 12 characters." });
  });

  it("maps each field to its own message", () => {
    const details = [
      detail("invite_code", "string_too_short", "too short", { min_length: 1 }),
      detail("email", "value_error", "Value error, not a valid email address"),
      detail("title", "string_too_long", "too long", { max_length: 300 }),
      detail("arxiv_id", "missing", "Field required"),
    ];
    expect(fieldErrorsFrom(details)).toEqual({
      invite_code: "Required.",
      email: "Not a valid email address.",
      title: "Must be at most 300 characters.",
      arxiv_id: "Required.",
    });
  });

  it("keeps the first error for a field", () => {
    const details = [detail("email", "value_error", "first"), detail("email", "missing", "second")];
    expect(fieldErrorsFrom(details)).toEqual({ email: "First." });
  });

  it("ignores anything that is not a body field error", () => {
    expect(fieldErrorsFrom(undefined)).toEqual({});
    expect(fieldErrorsFrom({ paper_id: 42 })).toEqual({});
    expect(fieldErrorsFrom([null, "text", { loc: ["path", "count"], msg: "bad" }])).toEqual({});
  });
});

describe("form-level fallback", () => {
  const failure = new ApiError(422, "Request failed validation.", { password: "Too short." });

  it("shows a known field's error only under that field", () => {
    expect(fieldError(failure, "password")).toBe("Too short.");
    expect(formError(failure, ["password"])).toBeNull();
  });

  it("keeps the general message when no field on the form matches", () => {
    expect(formError(failure, ["email"])).toBe("Request failed validation.");
    expect(formError(new Error("offline"), ["email"])).toBe("offline");
    expect(formError(null, ["email"])).toBeNull();
  });
});

describe("password hint", () => {
  it("states the same minimum the backend enforces", () => {
    const contract = readFileSync("../backend/app/contracts/auth.py", "utf8");
    expect(contract).toContain(`MIN_PASSWORD_LENGTH: Final[int] = ${MIN_PASSWORD_LENGTH}\n`);
  });
});
