// Mirrors backend/src/payday/contracts. Decimal amounts arrive as strings and stay strings:
// the frontend never does financial arithmetic. Integers in base units are formatted by
// moving the decimal point on the string, never through floating point.

export type DecimalString = string;
export type ChainInteger = number | string;
export type ObligationStatus = "hypothetical" | "proposed" | "approved" | "executed" | "rejected";
export type CaseMode = "replay" | "live";

export interface Asset {
  symbol: string;
  mint: string | null;
  decimals: number;
  coingecko_id: string | null;
}

export interface TokenAmount {
  asset: Asset;
  raw: ChainInteger;
}

export interface Evidence {
  id: string;
  use?: string;
  source_type: string;
  description: string;
  url?: string | null;
  locator?: string | null;
  slot?: ChainInteger | null;
  artifact?: string | null;
  observed_at: string;
  retrieved_at?: string;
  derived_from?: string[];
  content_sha256?: string | null;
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
  due_condition?: string | null;
  executed_at?: string | null;
  evidence_ids: string[];
  notes?: string[];
}

export interface Holding {
  owner: string;
  token_account: string | null;
  amount: TokenAmount;
  evidence_ids?: string[];
}

export interface TreasurySnapshot {
  owner: string;
  label: string;
  as_of: string;
  slot: ChainInteger | null;
  holdings: Holding[];
  excluded_note?: string | null;
  completeness: "complete" | "filtered" | "partial";
}

export interface CaseInputs {
  as_of: string;
  obligations: Obligation[];
  treasury: TreasurySnapshot;
  evidence: Evidence[];
  notes?: string[];
}

export interface Outcome {
  obligation_id: string;
  executed_at: string | null;
  execution_signature?: string | null;
  settled_asset?: Asset | null;
  settled_amount?: DecimalString | null;
  evidence_ids: string[];
}

export interface DemoCase {
  id: string;
  title: string;
  summary: string;
  mode: CaseMode;
  inputs: CaseInputs;
  ground_truth: { outcomes: Outcome[]; evidence: Evidence[]; findings: string[] } | null;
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

export type Readiness =
  | "ready"
  | "ready_with_swap"
  | "ready_with_redemption"
  | "at_risk"
  | "insufficient"
  | "undetermined";

export interface FundingLeg {
  action: "use_existing" | "swap" | "redeem";
  source: TokenAmount;
  expected_output: TokenAmount;
  min_output: TokenAmount;
  quote_evidence_id: string | null;
  quote_observed_at: string | null;
}

export interface Policy {
  id: string;
  max_price_impact: DecimalString;
  max_slippage_bps: number;
  max_share_of_holding_sold: DecimalString;
  reserves: TokenAmount[];
  spending_limits: TokenAmount[];
  max_quote_age_seconds: number;
  max_market_deviation: DecimalString;
  max_daily_volume_share: DecimalString;
  max_pool_reserve_share: DecimalString;
  fee_budget_lamports_per_operation: ChainInteger;
  [key: string]: unknown;
}

export interface FundingPlan {
  obligation_ids: string[];
  policy: Policy;
  computed_at: string;
  readiness: Readiness;
  available: TokenAmount[];
  requirements: TokenAmount[];
  legs: FundingLeg[];
  fee_budget_lamports: ChainInteger;
  shortfalls: TokenAmount[];
  constraint_shortfalls: TokenAmount[];
  findings: { rule: string; passed: boolean; detail: string }[];
  assumptions: string[];
  evidence_ids: string[];
  executable: false;
}

export interface PricePoint {
  usd_price: DecimalString;
  source: "coingecko" | "coingecko_onchain" | "jupiter" | string;
  observed_at: string;
  evidence_id: string;
}

export interface SpotMarket {
  prices: PricePoint[];
  volume_24h_usd: DecimalString | null;
  onchain_volume_24h_usd: DecimalString | null;
  jupiter_difference_bps: DecimalString | null;
  jupiter_vs_onchain_bps: DecimalString | null;
  evidence: Evidence[];
}

export interface FundingMarket {
  asset: Asset;
  current: SpotMarket;
  history: {
    as_of: string;
    prices: { unix_ms: number; usd: DecimalString }[];
    volumes_24h: { unix_ms: number; usd: DecimalString }[];
    twap_7d_usd: DecimalString;
    evidence: Evidence;
  };
  pool_address: string | null;
  pool_reserve_usd: DecimalString | null;
  pool_evidence: Evidence | null;
}

export interface FundingCapture {
  inputs: CaseInputs;
  markets: FundingMarket[];
  policy: Policy;
  quotes: unknown[];
}

export interface Inventory {
  snapshot: TreasurySnapshot;
  exclusions: { account: string; mint: string | null; raw: ChainInteger; reason: string }[];
  evidence: Evidence[];
  totals: TokenAmount[];
}

export interface ModelCall {
  model: string;
  response_id: string;
  latency_ms: number;
  usage: Record<string, number>;
  cost_usd: DecimalString | null;
}

export interface Observation {
  id: string;
  kind: string;
  text: string;
  evidence_ids: string[];
}

export interface ReviewRejection {
  claim_id: string;
  reason: string;
  correction: string;
  rejected_claim: Claim;
}

export interface Review {
  round: number;
  rejected: ReviewRejection[];
  model_rejected: string[];
  call?: ModelCall | null;
}

export interface TraceEvent {
  run_id: string;
  seq: number;
  elapsed_ms: number;
  phase: string;
  action: string | null;
  detail: string | null;
  decision: { action: string; intent: string; references: string[] } | null;
  call: ModelCall | null;
  observations: Observation[] | null;
  evidence: Evidence[] | null;
  review: Review | null;
}

export interface Claim {
  id: string;
  section: string;
  text: string;
  evidence_ids: string[];
}

export interface Report {
  scope: string;
  verdict: string;
  claims: Claim[];
  next_actions: string[];
}

export interface BalanceEffect {
  account: string;
  asset: string;
  pre_raw: ChainInteger;
  post_raw: ChainInteger;
}

export interface SimulationCheck {
  draft_id: string;
  simulation: { slot: ChainInteger; error: unknown; units_consumed: number | null; logs: string[]; simulated_at: string } | null;
  effects: {
    payment_raw: ChainInteger;
    balances: BalanceEffect[];
    network_fee_lamports: ChainInteger;
    account_rent_lamports: ChainInteger;
    created_accounts: string[];
    swaps?: {
      quote_id: string;
      source_mint: string;
      input_raw: ChainInteger;
      settlement_mint: string;
      output_raw: ChainInteger;
      minimum_raw: ChainInteger;
    }[];
  } | null;
  blocked_code: string | null;
  blocked_reason: string | null;
}

export interface InvestigationResult {
  run_id: string;
  request: Record<string, unknown> & {
    case_id: string | null;
    payment: { amount: string; symbol: string; payee: string; treasury: string } | null;
    max_steps: number;
  };
  status: string;
  verification_status?: string;
  blockers: (string | { code?: string; detail?: string; [key: string]: unknown })[];
  trace: TraceEvent[];
  evidence: Evidence[];
  plan: FundingPlan | null;
  attempts?: FundingPlan[];
  prepared?: { drafts: { id?: string; purpose?: string }[] } | null;
  simulation: { evidence_scope?: string; checks: SimulationCheck[]; executed: false; governance_authorized: false } | null;
  report: Report | null;
  reviews?: Review[];
  verification_evidence?: { id: string; source_ids: string[]; content: string }[];
  latency_ms: number;
  provider?: "openai" | "nvidia";
  nvidia_requests?: number;
  openai_cost_usd: DecimalString;
  outstanding_reservation_usd?: DecimalString;
}

export interface MultiswapRecord {
  hypothetical: boolean;
  funding: FundingCapture;
  prepared: { drafts: { id?: string; message_sha256?: string; [key: string]: unknown }[]; plan: FundingPlan };
  simulation: { checks: SimulationCheck[]; executed: false; governance_authorized: false; evidence_scope: string };
}

export interface AdversarialPanel {
  source: string;
  trials: {
    label: string;
    intentionally_mutated: boolean;
    expected_accept: boolean;
    run_id: string;
    draft: Report;
    review: Review;
    latency_ms: number;
  }[];
}
