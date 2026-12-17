import { describe, expect, it } from "vitest";
import { parseLimitError } from "./limits";

describe("parseLimitError", () => {
  it("reads a 402 limit error", () => {
    const err = {
      status: 402,
      data: {
        detail: {
          code: "limit_exceeded",
          limit: "documents",
          used: 5,
          max: 5,
          plan: "standard",
          message: "Full.",
        },
      },
    };
    expect(parseLimitError(err)).toEqual({
      code: "limit_exceeded",
      limit: "documents",
      used: 5,
      max: 5,
      plan: "standard",
      message: "Full.",
    });
  });
  it("reads a 403 lock", () => {
    expect(
      parseLimitError({ status: 403, data: { detail: { code: "tenant_read_only", message: "x" } } })
        ?.code,
    ).toBe("tenant_read_only");
  });
  it("ignores other errors", () => {
    expect(parseLimitError({ status: 403, data: { detail: "Forbidden" } })).toBeNull();
    expect(parseLimitError({ status: 402, data: { detail: { code: "nope" } } })).toBeNull();
    expect(
      parseLimitError({ status: 500, data: { detail: { code: "limit_exceeded" } } }),
    ).toBeNull();
    expect(parseLimitError(undefined)).toBeNull();
  });
});
