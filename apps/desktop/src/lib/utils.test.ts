import { describe, expect, it } from "vitest";

import { formatCustomerId, formatMicros, microsToInput, parseAmountToMicros, splitList } from "./utils";

describe("parseAmountToMicros", () => {
  it.each([
    ["1250", 1_250_000_000],
    ["1250,50", 1_250_500_000],
    ["1.250,50", 1_250_500_000],
    ["1,250.50", 1_250_500_000],
    ["0,000001", 1],
    ["15.000", 15_000_000_000],
    ["1.250.000", 1_250_000_000_000],
    ["12.5", 12_500_000],
    ["", null],
  ])("%s -> %s", (input, expected) => expect(parseAmountToMicros(input)).toBe(expected));

  it("rejects garbage and negatives", () => {
    expect(parseAmountToMicros("abc")).toBeNaN();
    expect(parseAmountToMicros("-5")).toBeNaN();
    expect(parseAmountToMicros("1,1234567")).toBeNaN();
  });

  it("round-trips through the input format", () => {
    expect(parseAmountToMicros(microsToInput(15_000_500_000))).toBe(15_000_500_000);
  });
});

describe("formatting", () => {
  it("formats customer IDs", () => expect(formatCustomerId("1234567890")).toBe("123-456-7890"));
  it("never formats without a currency symbol it was not given", () => {
    expect(formatMicros(1_500_000, null)).toBe("1,5");
    expect(formatMicros(null, "TRY")).toBe("—");
    expect(formatMicros(1_500_000, "TRY")).toContain("1,50");
  });
  it("splits lists on commas and newlines", () => expect(splitList("Muratpaşa, Konyaaltı\nKepez,,")).toEqual(["Muratpaşa", "Konyaaltı", "Kepez"]));
});
