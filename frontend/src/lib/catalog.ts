import type { ProvenanceKind } from "../components/Provenance";

// Human titles for the committed recordings. Outcomes, timings and costs always come from the
// record itself; this table only names what each run set out to answer.

export interface RecordMeta {
  prefix: string;
  title: string;
  question: string;
  provenance: ProvenanceKind[];
  group: "Recovery and failure" | "Governance cases" | "Held-out objectives" | "Outside scope";
  caseId?: string;
  order: number;
}

export const RECORDS: RecordMeta[] = [
  {
    prefix: "unseen-b7ee",
    title: "37.25 USDC that needed a second route",
    question: "Pay 37.25 USDC from the Jito treasury, which holds 4 USDC.",
    provenance: ["hypothetical", "simulated", "verified"],
    group: "Recovery and failure",
    order: 1,
  },
  {
    prefix: "unseen-8ce1",
    title: "The same 37.25 USDC, refused",
    question: "An earlier run of the same objective against another recorded market snapshot.",
    provenance: ["hypothetical", "blocked", "verified"],
    group: "Recovery and failure",
    order: 2,
  },
  {
    prefix: "intentionally-mutated-revision",
    title: "JIP-20 with a planted false claim",
    question: "A report claiming the JitoSOL reimbursement had already executed. Does review catch it?",
    provenance: ["historical", "verified"],
    group: "Recovery and failure",
    caseId: "jip20-tiprouter-reimbursement-2025",
    order: 3,
  },
  {
    prefix: "rent-68bd",
    title: "100 USDC under a tight fee allowance",
    question: "Can the payment fit a 200,000-lamport fee and rent budget?",
    provenance: ["hypothetical", "simulated", "blocked"],
    group: "Recovery and failure",
    order: 4,
  },
  {
    prefix: "payment-5064",
    title: "100 USDC: first adaptive recovery",
    question: "The first M5 run to retire a rejected route and fund through JitoSOL.",
    provenance: ["hypothetical", "simulated"],
    group: "Recovery and failure",
    order: 5,
  },
  {
    prefix: "rent-ae0f",
    title: "Tight fee allowance, repeated",
    question: "A repeat that stopped when a quote's block time postdated its response.",
    provenance: ["hypothetical", "blocked"],
    group: "Recovery and failure",
    order: 6,
  },
  {
    prefix: "nvidia-payment-repeat",
    title: "NVIDIA recovery, repeated",
    question: "Does a fresh set of quotes still cover the 100 USDC objective?",
    provenance: ["hypothetical", "simulated", "verified"],
    group: "Recovery and failure",
    order: 8,
  },
  {
    prefix: "nvidia-payment",
    title: "NVIDIA recovery with two swaps",
    question: "Can two sources fund 100 USDC after the SOL route fails?",
    provenance: ["hypothetical", "simulated", "verified"],
    group: "Recovery and failure",
    order: 7,
  },
  {
    prefix: "nvidia-rent-repeat",
    title: "NVIDIA fee cap, repeated",
    question: "Does the three-operation allowance still block the payment?",
    provenance: ["hypothetical", "simulated", "blocked", "verified"],
    group: "Recovery and failure",
    order: 9.5,
  },
  {
    prefix: "nvidia-rent",
    title: "NVIDIA fee cap",
    question: "Will fees and account rent fit the 300,000-lamport allowance?",
    provenance: ["hypothetical", "simulated", "blocked", "verified"],
    group: "Recovery and failure",
    order: 9,
  },
  {
    prefix: "jip20",
    title: "JIP-20 reimbursement",
    question: "Was 2,827.80 SOL coverable when the vote concluded?",
    provenance: ["historical", "verified"],
    group: "Governance cases",
    caseId: "jip20-tiprouter-reimbursement-2025",
    order: 10,
  },
  {
    prefix: "jip41",
    title: "JIP-41 subDAO budgets",
    question: "Can $3.5M of proposed JitoSOL-settled budgets be assessed at the captured cutoff?",
    provenance: ["recorded", "verified"],
    group: "Governance cases",
    caseId: "jip41-subdao-strategy-2027",
    order: 11,
  },
  {
    prefix: "jip5",
    title: "JIP-5 bug bounty",
    question: "Did the treasury hold 1,000,000 JTO and the fee allowance at cutoff?",
    provenance: ["historical", "verified"],
    group: "Governance cases",
    caseId: "jip5-bug-bounty-2024",
    order: 12,
  },
  {
    prefix: "jip8",
    title: "JIP-8 TipRouter rent",
    question: "Could 25,000 JitoSOL fund rent in native SOL by the cutoff?",
    provenance: ["historical", "verified"],
    group: "Governance cases",
    caseId: "jip8-tiprouter-rent-2024",
    order: 13,
  },
  {
    prefix: "direct",
    title: "1.75 USDC from existing balance",
    question: "A payment the treasury can make without any conversion.",
    provenance: ["hypothetical", "simulated", "verified"],
    group: "Held-out objectives",
    order: 20,
  },
  {
    prefix: "held-one-usdc",
    title: "1.23 USDC held-out payment",
    question: "A held-out objective frozen before verification scoring.",
    provenance: ["hypothetical", "simulated", "verified"],
    group: "Held-out objectives",
    order: 21,
  },
  {
    prefix: "held-small-sol",
    title: "0.000731 SOL held-out payment",
    question: "A native SOL payment frozen before verification scoring.",
    provenance: ["hypothetical", "simulated", "verified"],
    group: "Held-out objectives",
    order: 22,
  },
  {
    prefix: "held-inventory",
    title: "Jito treasury inventory",
    question: "What can be established about the whole treasury from finalized reads?",
    provenance: ["recorded", "verified"],
    group: "Held-out objectives",
    order: 23,
  },
  {
    prefix: "pyth-investigation",
    title: "Pyth strategic reserve mandate",
    question: "A real conversion obligation on a governance program Payday does not support.",
    provenance: ["recorded", "blocked"],
    group: "Outside scope",
    order: 30,
  },
];

export const FEATURED = "unseen-b7ee";

export function metaFor(id: string): RecordMeta {
  return (
    RECORDS.find((r) => id.startsWith(r.prefix)) ?? {
      prefix: id,
      title: id,
      question: "Recorded investigation",
      provenance: ["recorded"],
      group: "Held-out objectives",
      order: 99,
    }
  );
}

export function recordFor(catalog: string[], prefix: string): string | undefined {
  return catalog.find((id) => id.startsWith(prefix));
}
