import type { InvestigationResult } from "../api/types";

/** Match the final payment draft and every preceding diagnostic to its own bank receipt. */
export function finalSettlement({ prepared, simulation }: Pick<InvestigationResult, "prepared" | "simulation">) {
  if (!prepared || !simulation || (simulation.evidence_scope !== undefined && simulation.evidence_scope !== "atomic_workflow")) return null;
  const { drafts } = prepared;
  const { checks } = simulation;
  const final = checks.at(-1);
  if (!final?.effects || drafts.at(-1)?.purpose !== "obligation_payment" || drafts.length !== checks.length) return null;
  if (!checks.every((c, i) => c.draft_id && c.draft_id === drafts[i]?.id && c.effects && !c.blocked_code && !c.blocked_reason && c.simulation?.error === null)) return null;
  return /^\d+$/.test(String(final.effects.payment_raw)) && BigInt(final.effects.payment_raw) > 0n ? final : null;
}

export function validateOutcome(result: InvestigationResult): InvestigationResult {
  if ((result.status === "verified_simulation" || result.report?.verdict === "verified_simulation") && !finalSettlement(result)) {
    throw new Error("Payment unverified: the claimed settlement has no matching final atomic receipt.");
  }
  return result;
}
