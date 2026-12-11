// Provenance stamps. Every outcome on screen carries exactly one, and each has its own border
// treatment so the distinction never relies on colour alone.

export type ProvenanceKind = "live" | "historical" | "recorded" | "hypothetical" | "simulated" | "verified" | "blocked";

const TEXT: Record<ProvenanceKind, { label: string; title: string }> = {
  live: { label: "Live", title: "Read from mainnet or CoinGecko just now" },
  historical: { label: "Historical", title: "Reconstructed at a past slot; later facts held out" },
  recorded: { label: "Recorded", title: "A committed capture replayed as it was observed" },
  hypothetical: { label: "Hypothetical", title: "An objective posed for analysis; no governance authority" },
  simulated: { label: "Simulated", title: "Effects of an unsigned message in a bank simulation; never executed" },
  verified: { label: "Verified", title: "Passed the independent Astra review and deterministic rechecks" },
  blocked: { label: "Blocked", title: "Evidence could not support the payment" },
};

export function Stamp({ kind, detail }: { kind: ProvenanceKind; detail?: string }) {
  const t = TEXT[kind];
  return (
    <span className={`stamp stamp-${kind}`} title={detail ?? t.title}>
      {kind === "live" && <span className="stamp-pulse" aria-hidden="true" />}
      {t.label}
      <span className="visually-hidden">: {detail ?? t.title}</span>
    </span>
  );
}

export function ProvenanceKey() {
  return (
    <dl className="prov-key">
      {(["live", "historical", "recorded", "hypothetical", "simulated"] as const).map((k) => (
        <div key={k}>
          <dt>
            <Stamp kind={k} />
          </dt>
          <dd>{TEXT[k].title}</dd>
        </div>
      ))}
    </dl>
  );
}
