import type { InvestigationResult, TraceEvent } from "../api/types";

// Turns a recorded trace into a graph: every tool result, rejection, review and verdict is a node
// placed by elapsed time and tool family; edges follow the observation IDs the planner cited.

export const LANES = [
  { key: "evidence", label: "Chain & governance" },
  { key: "market", label: "CoinGecko markets" },
  { key: "liquidity", label: "Jupiter liquidity" },
  { key: "engine", label: "Funding engine" },
  { key: "simulation", label: "Bank simulation" },
  { key: "verification", label: "Independent review" },
] as const;

export type LaneKey = (typeof LANES)[number]["key"];

export type NodeKind = "tool" | "market" | "blocked" | "review-pass" | "review-reject" | "revise" | "verdict";

export interface TraceNode {
  id: string;
  seq: number;
  ms: number;
  lane: number;
  kind: NodeKind;
  action: string;
  label: string;
  detail: string;
  model: string | null;
  intent: string | null;
  event: TraceEvent;
}

export interface TraceEdge {
  from: string;
  to: string;
  astra: boolean;
}

export interface TraceGraph {
  nodes: TraceNode[];
  edges: TraceEdge[];
  duration: number;
}

export function laneOf(action: string | null): LaneKey {
  const a = action ?? "";
  if (a.startsWith("market")) return "market";
  if (a.startsWith("quote")) return "liquidity";
  if (a === "simulate") return "simulation";
  if (a === "verify" || a === "rebuild_report") return "verification";
  if (a === "funding" || a === "diagnose" || a.startsWith("compare") || a === "escalate") return "engine";
  return "evidence";
}

export function actionLabel(action: string | null): string {
  if (!action) return "Planner";
  const [head = "", tail] = action.split(":");
  const names: Record<string, string> = {
    treasury: "Treasury inventory",
    governance: "Governance record",
    forum: "Forum revision",
    payload: "Proposal payload",
    market: "Market read",
    quote: "Jupiter quote",
    funding: "Funding engine",
    simulate: "Unsigned simulation",
    diagnose: "Route diagnosis",
    verify: "Independent review",
    rebuild_report: "Rebuild report",
    escalate: "Escalation",
    compare_terms: "Compare terms",
  };
  const base = names[head] ?? head.replace(/_/g, " ");
  return tail ? `${base} · ${tail}` : base;
}

export function buildGraph(result: InvestigationResult): TraceGraph {
  const nodes: TraceNode[] = [];
  const edges: TraceEdge[] = [];
  const byObservation = new Map<string, string>();
  let lastDecision: TraceEvent | null = null;
  let lastNode: string | null = null;
  const laneIndex = (k: LaneKey) => LANES.findIndex((l) => l.key === k);

  for (const e of result.trace) {
    if (e.phase === "selected") {
      lastDecision = e;
      continue;
    }
    let kind: NodeKind | null = null;
    let lane: LaneKey = laneOf(e.action);
    if (e.phase === "observed") kind = lane === "market" ? "market" : "tool";
    else if (e.phase === "blocked" || e.phase === "failed") kind = "blocked";
    else if (e.phase === "reviewed") {
      kind = e.review && e.review.rejected.length ? "review-reject" : "review-pass";
      lane = "verification";
    } else if (e.phase === "revising") {
      kind = "revise";
      lane = "verification";
    } else if (e.phase === "finished" || e.phase === "escalated") {
      kind = "verdict";
      lane = "verification";
    }
    if (!kind) continue;
    const id = `n${e.seq}`;
    const decision = lastDecision?.action === e.action || kind === "blocked" ? lastDecision : null;
    nodes.push({
      id,
      seq: e.seq,
      ms: e.elapsed_ms,
      lane: laneIndex(lane),
      kind,
      action: e.action ?? e.phase,
      label: kind === "verdict" ? "Verdict" : kind === "revise" ? "Revision requested" : actionLabel(e.action),
      detail: e.detail ?? e.observations?.map((o) => o.text).join(" ") ?? "",
      model: decision?.decision ? (decision.call?.model ?? null) : null,
      intent: decision?.decision?.intent ?? null,
      event: e,
    });
    const refs = decision?.decision?.references ?? [];
    const sources = refs.map((r) => byObservation.get(r)).filter((x): x is string => !!x);
    const astra = (decision?.call?.model ?? "").includes("astra");
    if (sources.length) for (const s of new Set(sources)) edges.push({ from: s, to: id, astra });
    else if (lastNode) edges.push({ from: lastNode, to: id, astra });
    for (const o of e.observations ?? []) byObservation.set(o.id, id);
    lastNode = id;
    if (kind !== "blocked") lastDecision = null;
  }
  const duration = Math.max(result.latency_ms, ...nodes.map((n) => n.ms), 1);
  return { nodes, edges, duration };
}

export interface TraceTotals {
  decisions: number;
  lightning: number;
  sol: number;
  astra: number;
  blocked: number;
  reviews: number;
  rejected: number;
  tokensIn: number;
  tokensOut: number;
}

export function totals(result: InvestigationResult): TraceTotals {
  const t: TraceTotals = { decisions: 0, lightning: 0, sol: 0, astra: 0, blocked: 0, reviews: 0, rejected: 0, tokensIn: 0, tokensOut: 0 };
  for (const e of result.trace) {
    if (e.phase === "selected") {
      t.decisions += 1;
      if (e.call?.model.includes("astra")) t.astra += 1;
      else if (e.call?.model.includes("lightning")) t.lightning += 1;
      else if (e.call?.model.includes("gpt-6.2-sol")) t.sol += 1;
    }
    if (e.phase === "blocked" || e.phase === "failed") t.blocked += 1;
    if (e.phase === "reviewed") {
      t.reviews += 1;
      t.rejected += e.review?.rejected.length ?? 0;
    }
    if (e.call) {
      t.tokensIn += e.call.usage.input_tokens ?? 0;
      t.tokensOut += e.call.usage.output_tokens ?? 0;
    }
  }
  return t;
}
