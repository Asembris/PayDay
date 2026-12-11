import { expect, test } from "vitest";
import type { InvestigationResult, TraceEvent } from "../api/types";
import { buildGraph, laneOf, totals } from "./trace";

const call = (model: string) => ({ model, response_id: "r", latency_ms: 900, usage: { input_tokens: 10, output_tokens: 2 }, cost_usd: "0.001" });

function ev(e: Partial<TraceEvent> & { seq: number; phase: string }): TraceEvent {
  return { elapsed_ms: e.seq * 1000, action: null, detail: null, ...e } as TraceEvent;
}

const result = {
  latency_ms: 9000,
  trace: [
    ev({ seq: 1, phase: "selected", action: "treasury", call: call("gpt-6.2-sol"), decision: { action: "treasury", intent: "read", references: [] } }),
    ev({ seq: 2, phase: "observed", action: "treasury", observations: [{ id: "o1", kind: "k", text: "t", evidence_ids: [] }] }),
    ev({ seq: 3, phase: "selected", action: "simulate", call: call("gpt-6.2-sol"), decision: { action: "simulate", intent: "x", references: ["o1"] } }),
    ev({ seq: 4, phase: "blocked", action: "simulate", detail: "slippage" }),
    ev({ seq: 5, phase: "reviewed", review: { round: 0, rejected: [] } as never }),
    ev({ seq: 6, phase: "finished", detail: "verified_simulation" }),
  ],
} as unknown as InvestigationResult;

test("lanes follow tool families", () => {
  expect(laneOf("market:JTO")).toBe("market");
  expect(laneOf("quote:SOL")).toBe("liquidity");
  expect(laneOf("simulate")).toBe("simulation");
  expect(laneOf("diagnose")).toBe("engine");
});

test("builds nodes for results, rejections and verdicts, linked by cited observations", () => {
  const g = buildGraph(result);
  expect(g.nodes.map((n) => n.kind)).toEqual(["tool", "blocked", "review-pass", "verdict"]);
  expect(g.edges[0]).toEqual({ from: "n2", to: "n4", astra: false });
  expect(g.duration).toBe(9000);
  expect(g.nodes[1]!.intent).toBe("x");
});

test("counts decisions and rejections", () => {
  const t = totals(result);
  expect(t).toMatchObject({ decisions: 2, sol: 2, astra: 0, blocked: 1, reviews: 1, rejected: 0, tokensIn: 20 });
});
