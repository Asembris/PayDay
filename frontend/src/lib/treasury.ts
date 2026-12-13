import { useEffect, useState } from "react";
import { hasInvitation } from "../api/live";
import { api, JITO_TREASURY } from "../api/client";
import type { Inventory, SpotMarket, TreasurySnapshot } from "../api/types";
import { addDecimals, fromRaw, multiplyDecimal } from "./format";

// The overview's treasury: the committed December 11 capture renders at once, then a live read
// replaces it in place when the backend's providers answer. Valuation is exact decimal arithmetic;
// shares are integer basis points, so nothing displayed passes through floating point.

export const SYMBOLS = ["JTO", "JitoSOL", "SOL", "USDC"] as const;

export const HOLDING_COLORS: Record<string, string> = {
  JTO: "#2e6b5b",
  JitoSOL: "#a8863a",
  SOL: "#1a2a33",
  USDC: "#2a6a86",
  wSOL: "#36506b",
  PYUSD: "#65775d",
};

export interface Holding {
  symbol: string;
  /** Exact held quantity, decimal string. */
  quantity: string;
  raw: string;
  decimals: number;
  /** CoinGecko aggregate USD price, decimal string, when available. */
  price: string | null;
  priceAsOf: string | null;
  /** Exact indicative USD value (quantity × aggregate price). */
  value: string | null;
  /** Share of indicative value in basis points, rounded half-up. */
  shareBps: number;
}

export interface TreasuryView {
  provenance: "live" | "recorded";
  snapshot: TreasurySnapshot;
  holdings: Holding[];
  /** Exact indicative total of valued holdings. */
  total: string;
  /** Held assets with no CoinGecko price in this reading, left out of the total. */
  unpriced: string[];
  evidence: Inventory["evidence"];
}

export interface TreasuryState {
  view: TreasuryView | null;
  /** True while a live read is still being attempted over a shown capture. */
  upgrading: boolean;
  /** Why the live read did not replace the capture, if it did not. */
  liveError: string | null;
  error: string | null;
}

function aggregate(p: SpotMarket | null | undefined): string | null {
  return p?.prices.find((x) => x.source === "coingecko")?.usd_price ?? null;
}

export function freshAggregate(m: SpotMarket | null, now = Date.now()): string | null {
  const quote = m?.prices.find(p => p.source === "coingecko");
  if (!quote) return null;
  const age = now - Date.parse(quote.observed_at);
  return age >= 0 && age <= 900_000 ? quote.usd_price : null;
}

export function hasValuation(view: TreasuryView): boolean {
  return !view.unpriced.length || view.holdings.some(h => BigInt(h.raw) > 0n && h.value !== null);
}

function bpsOf(value: string, total: string): number {
  // Integer basis points with half-up rounding, from exact decimals scaled to a common integer.
  const scale = Math.max(value.split(".")[1]?.length ?? 0, total.split(".")[1]?.length ?? 0);
  const toInt = (v: string) => {
    const [i = "0", f = ""] = v.split(".");
    return BigInt(i + f.padEnd(scale, "0").slice(0, scale));
  };
  const t = toInt(total);
  if (t === 0n) return 0;
  return Number((toInt(value) * 20000n + t) / (2n * t));
}

export function valuate(
  provenance: TreasuryView["provenance"],
  snapshot: TreasurySnapshot,
  totals: { symbol: string; raw: string | number; decimals: number }[],
  prices: Record<string, string | null>,
  evidence: Inventory["evidence"],
  priceTimes: Record<string, string | undefined> = {},
): TreasuryView {
  const symbols = new Set<string>([...SYMBOLS, ...totals.filter(t => BigInt(t.raw) > 0n).map(t => t.symbol)]);
  const partial = [...symbols].map((symbol) => {
    const t = totals.find((x) => x.symbol === symbol);
    const raw = t ? String(t.raw) : "0";
    const decimals = t?.decimals ?? 0;
    const quantity = t ? fromRaw(raw, decimals) : "0";
    const price = prices[symbol] ?? null;
    const value = t && price ? multiplyDecimal(quantity, price) : null;
    return { symbol, raw, decimals, quantity, price, value, priceAsOf: price ? priceTimes[symbol] ?? null : null };
  });
  const total = addDecimals(partial.map((h) => h.value ?? "0"));
  return {
    provenance,
    snapshot,
    total,
    evidence,
    unpriced: partial.filter((h) => h.raw !== "0" && !h.price).map((h) => h.symbol),
    holdings: partial.map((h) => ({ ...h, shareBps: h.value ? bpsOf(h.value, total) : 0 })),
  };
}

export async function loadRecorded(): Promise<TreasuryView> {
  const cap = await api.fundingCapture();
  const sums = new Map<string, { raw: bigint; decimals: number }>();
  for (const h of cap.inputs.treasury.holdings) {
    const s = sums.get(h.amount.asset.symbol) ?? { raw: 0n, decimals: h.amount.asset.decimals };
    s.raw += BigInt(h.amount.raw);
    sums.set(h.amount.asset.symbol, s);
  }
  return valuate(
    "recorded",
    cap.inputs.treasury,
    [...sums].map(([symbol, v]) => ({ symbol, raw: v.raw.toString(), decimals: v.decimals })),
    Object.fromEntries(cap.markets.map((m) => [m.asset.symbol, aggregate(m.current)])),
    [...cap.inputs.evidence, ...cap.markets.flatMap((m) => m.current.evidence)],
    Object.fromEntries(cap.markets.map(m => [m.asset.symbol, m.current.prices.find(p => p.source === "coingecko")?.observed_at])),
  );
}

export async function loadLive(): Promise<TreasuryView> {
  const inv = await api.liveTreasury(JITO_TREASURY);
  const held = [...new Set(inv.totals.filter(t => BigInt(t.raw) > 0n).map(t => t.asset.symbol))];
  const markets = await Promise.all(held.map(async (s) => [s, await api.liveMarket(s).catch(() => null)] as const));

  return valuate(
    "live",
    inv.snapshot,
    inv.totals.map((t) => ({ symbol: t.asset.symbol, raw: t.raw, decimals: t.asset.decimals })),
    Object.fromEntries(markets.map(([s, m]) => [s, freshAggregate(m)])),
    [...inv.evidence, ...markets.flatMap(([, m]) => m?.evidence ?? [])],
    Object.fromEntries(markets.map(([symbol, m]) => [symbol, m?.prices.find(p => p.source === "coingecko")?.observed_at])),
  );
}

/** Capture first, live second: the page is never empty while the live read is in flight. */
export function useTreasury(): TreasuryState {
  const [state, setState] = useState<TreasuryState>({ view: null, upgrading: hasInvitation(), liveError: null, error: null });
  useEffect(() => {
    let alive = true;
    loadRecorded()
      .then((view) => alive && setState((s) => (s.view?.provenance === "live" ? s : { ...s, view })))
      .catch((e: unknown) => alive && setState((s) => ({ ...s, error: s.view ? null : String(e) })));
    if (!hasInvitation()) return () => { alive = false; };
    loadLive()
      .then((view) => alive && setState({ view, upgrading: false, liveError: null, error: null }))
      .catch(
        (e: unknown) =>
          alive && setState((s) => ({ ...s, upgrading: false, liveError: e instanceof Error ? e.message : String(e) })),
      );
    return () => {
      alive = false;
    };
  }, []);
  return state;
}

/** Geometry weight for the seal: share of value as a 0..1 float. Never displayed. */
export function weightOf(h: Holding): number {
  return h.shareBps / 10000;
}

/** Basis points as an exact percentage string, e.g. 9789 → "97.89%". */
export function sharePercent(bps: number): string {
  return `${Math.floor(bps / 100)}.${String(bps % 100).padStart(2, "0")}%`;
}

/** How to label the total honestly, naming any holding it leaves out. */
export function totalLabel(view: TreasuryView): string {
  if (!hasValuation(view)) return `No price coverage for ${view.unpriced.join(", ")} in this reading`;
  return view.unpriced.length
    ? `indicative value of priced holdings; ${view.unpriced.join(" and ")} unpriced in this reading`
    : "indicative value at CoinGecko prices";
}
