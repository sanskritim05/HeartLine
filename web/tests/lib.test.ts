import { describe, expect, it } from "vitest";
import { parseDigit } from "../lib/keypad";
import { firstName, isE164, lineLabel, normalizePhone } from "../lib/phone";
import { sortByUrgency } from "../lib/status";
import type { Level } from "../lib/types";

describe("keypad parsing (mirrors Python)", () => {
  it.each([
    ["1", "yes"],
    ["2", "no"],
    ["3", "unsure"],
    ["9", null],
    ["", null],
    [null, null],
    [" 1", "yes"],
    ["12", "yes"],
  ])("%s -> %s", (d, expected) => {
    expect(parseDigit(d as string | null)).toBe(expected);
  });
});

describe("phone helpers", () => {
  it("normalizes like the worker's line_key_for", () => {
    expect(normalizePhone("+1 (410) 555-1234")).toBe("+14105551234");
    expect(normalizePhone("410-555-1234")).toBe("+14105551234");
    expect(normalizePhone("upload:smartphone_local")).toBe("upload:smartphone_local");
    expect(normalizePhone(null)).toBe("unknown");
  });
  it("validates E.164", () => {
    expect(isE164("+14105551234")).toBe(true);
    expect(isE164("4105551234")).toBe(false);
  });
  it("labels lines", () => {
    expect(lineLabel("+14105551234")).toBe("(410) 555-1234");
    expect(lineLabel("upload:smartphone_local")).toBe("Upload (smartphone local)");
  });
  it("first name", () => {
    expect(firstName("Maria Lopez")).toBe("Maria");
  });
});

describe("patient list order", () => {
  it("sorts red > yellow > calibrating > green > unusable > none", () => {
    const mk = (name: string, latest_level: Level | null) => ({ name, latest_level, last_call_at: null });
    const sorted = sortByUrgency([
      mk("g", "green"),
      mk("n", null),
      mk("c", "calibrating"),
      mk("r", "red"),
      mk("u", "unusable"),
      mk("y", "yellow"),
    ]);
    expect(sorted.map((s) => s.name)).toEqual(["r", "y", "c", "g", "u", "n"]);
  });
});
