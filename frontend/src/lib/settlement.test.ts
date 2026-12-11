import { expect, test } from "vitest";
import { finalSettlement, validateOutcome } from "./settlement";
import type { InvestigationResult } from "../api/types";

function receipt(scope = "atomic_workflow", payment = "37250000") {
  const drafts = [{ id: "a", purpose: "funding_swap" }, { id: "b", purpose: "obligation_payment" }];
  return { prepared: {drafts}, simulation: {evidence_scope: scope, checks: drafts.map((d, i) => ({
    draft_id: d.id, effects: {payment_raw: i ? payment : 0}, simulation: {error: null}
  }))} } as unknown as InvestigationResult;
}
test("selects the final matched payment, never a swap diagnostic", () => {
  expect(finalSettlement(receipt())?.draft_id).toBe("b");
  const independent = receipt("independent_swap_diagnostics");
  expect(finalSettlement(independent)).toBeNull();
  expect(() => validateOutcome({ ...independent, status: "verified_simulation" })).toThrow("Payment unverified");
  expect(finalSettlement(receipt("atomic_workflow", "0"))).toBeNull();
});
test("rejects missing, mismatched and failed receipts", () => {
  for (const mutate of [
    (r: InvestigationResult) => r.simulation!.checks.pop(),
    (r: InvestigationResult) => { r.simulation!.checks[1]!.draft_id = "other"; },
    (r: InvestigationResult) => { r.simulation!.checks[0]!.blocked_code = "failed"; },
  ]) { const r = receipt(); mutate(r); expect(finalSettlement(r)).toBeNull(); }
});
