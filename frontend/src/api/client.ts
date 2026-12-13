import { validateOutcome } from "../lib/settlement";
import { judgeHeaders } from "./live";
import { parseWire } from "./json";
import type {
  AdversarialPanel,
  CaseAudit,
  CaseSummary,
  DemoCase,
  FundingCapture,
  FundingPlan,
  Inventory,
  InvestigationResult,
  MultiswapRecord,
  SpotMarket,
} from "./types";

async function getJson<T>(path: string, signal?: AbortSignal): Promise<T> {
  const res = await fetch(path, { headers: { Accept: "application/json", ...(path.startsWith("/api/evidence/") ? judgeHeaders() : {}) }, redirect: "error", signal });
  if (!res.ok) {
    let detail = "";
    try {
      const body = (await res.json()) as { detail?: unknown };
      if (typeof body.detail === "string") detail = `: ${body.detail}`;
    } catch {
      /* body was not JSON */
    }
    throw new Error(`${path} failed with ${res.status}${detail}`);
  }
  return parseWire<T>(await res.text());
}

const enc = encodeURIComponent;
const cache = new Map<string, Promise<unknown>>();

// Recorded artifacts are immutable for the life of a page; cache them so view changes are free.
function once<T>(path: string): Promise<T> {
  let hit = cache.get(path) as Promise<T> | undefined;
  if (!hit) {
    hit = getJson<T>(path);
    hit.catch(() => cache.delete(path));
    cache.set(path, hit);
  }
  return hit;
}

// Live reads reach rate-limited providers through the backend. Queue them one at a time, retry a
// transient upstream failure once, and reuse a result for a minute across views and remounts.
const LIVE_TTL_MS = 60_000;
const live = new Map<string, { at: number; value: Promise<unknown> }>();
let queue: Promise<unknown> = Promise.resolve();

function liveRead<T>(path: string): Promise<T> {
  const hit = live.get(path);
  if (hit && Date.now() - hit.at < LIVE_TTL_MS) return hit.value as Promise<T>;
  const run = async () => {
    try {
      return await getJson<T>(path);
    } catch (e) {
      if (!(e instanceof Error) || !/ 50[234]/.test(e.message)) throw e;
      await new Promise((r) => setTimeout(r, 700));
      return getJson<T>(path);
    }
  };
  const value = queue.then(run, run);
  queue = value.catch(() => undefined);
  value.catch(() => live.delete(path));
  live.set(path, { at: Date.now(), value });
  return value;
}

export type PolicyParams = Partial<
  Record<
    | "amount"
    | "max_price_impact"
    | "max_share_of_holding_sold"
    | "max_market_deviation"
    | "max_daily_volume_share"
    | "max_pool_reserve_share"
    | "fee_budget_lamports_per_operation",
    string
  >
>;

export const JITO_TREASURY = "5eosrve6LktMZgVNszYzebgmmC7BjLK8NoWyRQtcmGTF";

export const api = {
  cases: () => getJson<CaseSummary[]>("/api/cases"),
  audit: (id: string) => getJson<CaseAudit>(`/api/cases/${enc(id)}/audit`),
  case: (id: string) => once<DemoCase>(`/api/cases/${enc(id)}`),
  caseFunding: (id: string) => once<FundingPlan>(`/api/cases/${enc(id)}/funding`),
  availability: () => getJson<{ reads: boolean; investigations: boolean }>("/api/investigations/availability"),
  recordedCatalog: () => once<string[]>("/api/investigations/recorded"),
  recorded: (id: string) => once<InvestigationResult>(`/api/investigations/recorded/${enc(id)}`).then(validateOutcome),
  fundingCapture: () => once<FundingCapture>("/api/records/funding/capture"),
  fundingPlan: (params: PolicyParams, signal?: AbortSignal) =>
    getJson<FundingPlan>(`/api/records/funding/plan?${new URLSearchParams(params as Record<string, string>)}`, signal),
  multiswap: () => once<MultiswapRecord>("/api/records/artifacts/multiswap"),
  multiswapBlocked: () => once<{ funding: FundingCapture; plan: FundingPlan }>("/api/records/artifacts/multiswap-blocked"),
  adversarial: () => once<AdversarialPanel>("/api/records/artifacts/adversarial"),
  liveTreasury: (owner = JITO_TREASURY, refresh = false) => {
    const path = `/api/evidence/live/treasuries/${enc(owner)}`;
    if (refresh) live.delete(path);
    return liveRead<Inventory>(path);
  },
  liveMarket: (symbol: string) => liveRead<SpotMarket>(`/api/evidence/live/markets/${enc(symbol)}`),
};
