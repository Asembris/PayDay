import { describe, expect, test } from "vitest";
import { amount, bps, delta, formatDecimal, fromRaw, percentOfFraction, readinessLabel, roundDecimal, short, usd } from "./format";

describe("exact decimal formatting", () => {
  test("shifts base units without floating point", () => {
    expect(fromRaw("210150709070881107", 9)).toBe("210150709.070881107");
    expect(fromRaw(4000000, 6)).toBe("4");
    expect(fromRaw(5, 9)).toBe("0.000000005");
    expect(fromRaw(-1508950, 9)).toBe("-0.00150895");
  });

  test("groups thousands and limits places", () => {
    expect(amount("12245570205814", 9, 2)).toBe("12,245.57");
    expect(formatDecimal("2827.801435757", 4)).toBe("2,827.8014");
  });

  test("rounds half up on strings", () => {
    expect(roundDecimal("0.125", 2)).toBe("0.13");
    expect(roundDecimal("9.995", 2)).toBe("10.00");
  });

  test("signed deltas", () => {
    expect(delta(0, 60000000, 6)).toBe("+60");
    expect(delta(4000000, 2513969, 6)).toBe("−1.486031");
  });

  test("percent and basis points", () => {
    expect(percentOfFraction("0.001")).toBe("0.1%");
    expect(percentOfFraction("0.25")).toBe("25%");
    expect(percentOfFraction("1")).toBe("100%");
    expect(bps("-10.1105")).toBe("−10.1 bps");
    expect(usd("0.157149", 4)).toBe("$0.1571");
  });

  test("labels", () => {
    expect(readinessLabel("ready_with_swap")).toMatch(/swap/i);
    expect(short("5eosrve6LktMZgVNszYzebgmmC7BjLK8NoWyRQtcmGTF")).toBe("5eos…mGTF");
  });
});
