// Mirrors backend/src/payday/contracts. Decimal amounts arrive as strings and stay strings:
// the frontend never does financial arithmetic.

export type DecimalString = string;
export type ObligationStatus = "hypothetical" | "proposed" | "approved" | "executed" | "rejected";
export type CaseMode = "replay" | "live";

export interface Asset {
  symbol: string;
  mint: string | null;
  decimals: number;
  coingecko_id: string | null;
}

export interface Obligation {
  id: string;
  title: string;
  source_reference: string | null;
  status: ObligationStatus;
  payee: { label: string; address: string | null };
  denomination: "token" | "usd";
  denomination_asset?: Asset | null;
  amount: DecimalString;
  settlement_asset: Asset;
  pricing_rule: string;
  executed_at: string | null;
  evidence_ids: string[];
}

export interface CaseSummary {
  id: string;
  title: string;
  mode: CaseMode;
  as_of: string;
  obligations: number;
  has_ground_truth: boolean;
}

export interface AuditIssue {
  obligation_id: string;
  code: string;
  message: string;
}

export interface CaseAudit {
  case_id: string;
  open_obligation_ids: string[];
  issues: AuditIssue[];
  readiness?: "undetermined" | null;
}
