import { validateOutcome } from "../lib/settlement";
import { parseWire } from "./json";
import type { InvestigationResult, TraceEvent } from "./types";

// The judge supplies their own invitation. Keep it in memory for this tab only.
let invitation = "";
export function setInvitation(value: string) {
  if (value && !window.isSecureContext) throw new Error("Open Payday over HTTPS to use an invitation.");
  invitation = value;
}
export function hasInvitation() { return invitation.length > 0; }
export function judgeHeaders(): Record<string, string> {
  return invitation ? { "X-Payday-Invitation": invitation } : {};
}

export type InvestigationTarget = { treasury: string } | { proposal: string } | {
  payment: { treasury: string; payee: string; symbol: "USDC" | "SOL"; amount: string; deadline: string; hypothetical: true };
};
export async function streamInvestigation(target: InvestigationTarget,
  signal: AbortSignal, onEvent: (event: TraceEvent) => void): Promise<InvestigationResult> {
  const res = await fetch("/api/investigations/stream", {
    method: "POST", redirect: "error", signal: AbortSignal.any([signal, AbortSignal.timeout(200_000)]),
    headers: { ...judgeHeaders(), "Content-Type": "application/json", Accept: "application/x-ndjson" },
    body: JSON.stringify({ ...target, max_cost_usd: "0.50", timeout_seconds: 180 }),
  });
  if (!res.ok || !res.body) throw new Error(`Live investigation unavailable (${res.status}). ${res.status === 401 ? "Check your judge invitation." : res.status === 429 ? "The deployment allowance or admission limit was reached." : "Check the service and try again."}`);
  const reader = res.body.pipeThrough(new TextDecoderStream()).getReader();
  let pending = "";
  let result: InvestigationResult | undefined;
  let runId: string | undefined;
  let seq = -1;
  const consume = (line: string) => {
    if (!line.trim()) return;
    const item = parseWire<TraceEvent | InvestigationResult>(line);
    if (result || !item.run_id || (runId && runId !== item.run_id)) throw new Error("Inconsistent investigation stream");
    runId = item.run_id;
    if ("phase" in item && item.seq > seq) { seq = item.seq; onEvent(item); }
    else if ("status" in item && Array.isArray(item.trace)) result = item;
    else throw new Error("Invalid investigation event");
  };
  try {
    for (;;) {
      const { done, value } = await reader.read();
      if (done) break;
      pending += value;
      const lines = pending.split("\n");
      pending = lines.pop()!;
      lines.forEach(consume);
    }
    consume(pending);
  } finally { await reader.cancel(); reader.releaseLock(); }
  if (!result) throw new Error("Stream interrupted before a final report. A new run requires your confirmation.");
  return validateOutcome(result);
}
