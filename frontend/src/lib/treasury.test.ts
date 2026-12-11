import { describe, expect, test } from "vitest";
import type { TreasurySnapshot } from "../api/types";
import { valuate } from "./treasury";

const snapshot = { owner: "x", as_of: "2026-12-11T00:00:00Z", slot: null, completeness: "partial", holdings: [] } as unknown as TreasurySnapshot;

describe("treasury valuation", () => {
  test("values holdings exactly and shares them in basis points", () => {
    const view = valuate(
      "recorded",
      snapshot,
      [
        { symbol: "JTO", raw: "300000000000", decimals: 9 },
        { symbol: "USDC", raw: "100000000", decimals: 6 },
      ],
      { JTO: "0.25", USDC: "1" },
      [],
    );
    expect(view.total).toBe("175");
    const jto = view.holdings.find((h) => h.symbol === "JTO")!;
    expect(jto.quantity).toBe("300");
    expect(jto.value).toBe("75");
    expect(jto.shareBps).toBe(4286);
    expect(view.holdings.find((h) => h.symbol === "USDC")!.shareBps).toBe(5714);
  });
  test("leaves unpriced or unheld assets out of the total", () => {
    const view = valuate("live", snapshot, [{ symbol: "SOL", raw: "1000000000", decimals: 9 }], {}, []);
    expect(view.total).toBe("0");
    expect(view.holdings.find((h) => h.symbol === "SOL")!.value).toBeNull();
    expect(view.holdings.find((h) => h.symbol === "JTO")!.quantity).toBe("0");
    expect(view.unpriced).toEqual(["SOL"]);
  });
});
