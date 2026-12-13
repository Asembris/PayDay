import { act, renderHook, waitFor } from "@testing-library/react";
import { api } from "../api/client";
import { afterEach, describe, expect, test, vi } from "vitest";
import type { FundingCapture, Inventory, SpotMarket, TreasurySnapshot } from "../api/types";
import { freshAggregate, hasValuation, useTreasury, valuate } from "./treasury";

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
  test("includes additional held mints and discloses their missing prices", () => {
    const view = valuate("live", snapshot, [
      { symbol: "wSOL", raw: "9007199254740993", decimals: 9 },
      { symbol: "PYUSD", raw: "1", decimals: 6 },
    ], { wSOL: "0.00000000000001" }, []);
    expect(view.unpriced).toEqual(["PYUSD"]);
    expect(hasValuation(view)).toBe(true);
    expect(view.holdings.find(h => h.symbol === "wSOL")?.shareBps).toBe(10000);
  });
  test("rejects stale and future aggregate observations", () => {
    const market = {prices: [{source: "coingecko", observed_at: snapshot.as_of, usd_price: "2"}]} as SpotMarket;
    const time = Date.parse(snapshot.as_of);
    expect(freshAggregate(market, time)).toBe("2");
    expect(freshAggregate(market, time + 900001)).toBeNull();
    expect(freshAggregate(market, time - 1)).toBeNull();
  });
  test("leaves unpriced or unheld assets out of the total", () => {
    const view = valuate("live", snapshot, [{ symbol: "SOL", raw: "1000000000", decimals: 9 }], {}, []);
    expect(view.total).toBe("0");
    expect(view.holdings.find((h) => h.symbol === "SOL")!.value).toBeNull();
    expect(view.holdings.find((h) => h.symbol === "JTO")!.quantity).toBe("0");
    expect(view.unpriced).toEqual(["SOL"]);
    expect(hasValuation(view)).toBe(false);
  });
});


afterEach(() => vi.restoreAllMocks());

test("retains fresh balances when every price fails and a recording arrives late", async () => {
  vi.spyOn(await import("../api/live"), "hasInvitation").mockReturnValue(true);
  let finish!: (capture: FundingCapture) => void;
  vi.spyOn(api, "fundingCapture").mockReturnValue(new Promise(resolve => { finish = resolve; }));
  vi.spyOn(api, "liveTreasury").mockResolvedValue({snapshot, totals: [
    { asset: { symbol: "PYUSD", decimals: 6, mint: null, coingecko_id: null }, raw: "9007199254740993" }
  ], exclusions: [], evidence: []} satisfies Inventory);
  vi.spyOn(api, "liveMarket").mockRejectedValue(new Error("price unavailable"));
  const {result} = renderHook(useTreasury);
  await waitFor(() => expect(result.current.view?.provenance).toBe("live"));
  await act(async () => finish({inputs: {treasury: snapshot, evidence: []}, markets: []} as unknown as FundingCapture));
  expect(result.current.view?.provenance).toBe("live");
  expect(result.current.view?.unpriced).toEqual(["PYUSD"]);
  expect(hasValuation(result.current.view!)).toBe(false);
});
