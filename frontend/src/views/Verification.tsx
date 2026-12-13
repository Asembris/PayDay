import { useState } from "react";
import { api } from "../api/client";
import type { AdversarialPanel } from "../api/types";
import { Stamp } from "../components/Provenance";
import { Loading, Problem } from "../components/ui";
import { recordFor } from "../lib/catalog";
import { seconds, sentence } from "../lib/format";
import { href } from "../lib/router";
import { useAsync } from "../lib/useAsync";
import { ViewHead } from "../components/Engraving";

const TRIAL_TITLE: Record<string, string> = {
  unaltered_control: "Unaltered report",
  fabricated_amount: "Fabricated amount",
  irrelevant_citation: "Real citation, wrong claim",
  wrong_asset: "Wrong asset",
  stale_quote: "Stale quote called executable",
  governance_approval: "Invented governance approval",
  actual_execution: "Simulation described as execution",
};

// Published in docs/backend-hardening.md, reproducible with scripts/summarize_panel.py.
const PANEL = [
  { config: "Deterministic rechecks", valid: 10, invalid: 30 },
  { config: "Astra review alone", valid: 10, invalid: 19 },
  { config: "NVIDIA Ultra review alone", valid: 10, invalid: 11 },
  { config: "Rechecks with either reviewer", valid: 10, invalid: 30 },
];

export default function Verification() {
  const state = useAsync(async () => {
    const [panel, catalog] = await Promise.all([
      api.adversarial(),
      api.recordedCatalog(),
    ]);
    return { panel, catalog };
  }, []);
  return (
    <div className="view verification">
      <ViewHead
        title="Nothing is released until a second model agrees"
        lobes={8}
      >
        <p className="lede">
          Deterministic tools assemble the report and recheck its quantities.
          A separate model reviews each claim against its cited evidence.
          The original runs use Sol and Astra. The experimental NVIDIA runs
          use Lightning and Ultra. Reports that fail review after two revisions are withheld.
        </p>
      </ViewHead>
      {state.status === "loading" && (
        <Loading what="the verification records" />
      )}
      {state.status === "error" && (
        <Problem what="the verification records" error={state.error} />
      )}
      {state.status === "ready" && (
        <>
          <Trials panel={state.data.panel} />
          <Revision catalog={state.data.catalog} />
        </>
      )}
      <Panel />
    </div>
  );
}

function Trials({ panel }: { panel: AdversarialPanel }) {
  const [open, setOpen] = useState<string>(panel.trials[1]?.label ?? "");
  const trial = panel.trials.find((t) => t.label === open);
  const caught = panel.trials.filter(
    (t) => t.intentionally_mutated && t.review.rejected.length > 0,
  ).length;
  const mutated = panel.trials.filter((t) => t.intentionally_mutated).length;
  return (
    <section className="section" aria-labelledby="trials-title">
      <header className="section-head">
        <h2 id="trials-title">
          Six planted lies and one honest report <Stamp kind="recorded" />
        </h2>
        <p className="section-lede">
          Each draft changed exactly one claim in a genuine report of a 100 USDC
          payment while keeping the true evidence. Astra rejected {caught} of{" "}
          {mutated} and accepted the unaltered control.
        </p>
      </header>
      <div className="trials">
        <div
          className="trial-tabs"
          role="tablist"
          aria-label="Adversarial trials"
          aria-orientation="vertical"
          onKeyDown={(e) => {
            const i = panel.trials.findIndex((t) => t.label === open);
            const step =
              e.key === "ArrowDown" || e.key === "ArrowRight"
                ? 1
                : e.key === "ArrowUp" || e.key === "ArrowLeft"
                  ? -1
                  : 0;
            const to =
              e.key === "Home"
                ? 0
                : e.key === "End"
                  ? panel.trials.length - 1
                  : step
                    ? (i + step + panel.trials.length) % panel.trials.length
                    : -1;
            if (to < 0) return;
            e.preventDefault();
            const label = panel.trials[to]!.label;
            setOpen(label);
            document.getElementById(`tab-${label}`)?.focus();
          }}
        >
          {panel.trials.map((t) => {
            const pass = t.review.rejected.length === 0;
            const correct = pass === t.expected_accept;
            return (
              <button
                key={t.label}
                role="tab"
                type="button"
                id={`tab-${t.label}`}
                aria-selected={open === t.label}
                tabIndex={open === t.label ? 0 : -1}
                aria-controls="trial-panel"
                onClick={() => setOpen(t.label)}
                data-outcome={pass ? "accepted" : "rejected"}
              >
                <span className="trial-name">
                  {TRIAL_TITLE[t.label] ?? sentence(t.label)}
                </span>
                <span className="trial-result">
                  {pass ? "Accepted" : "Rejected"}
                  {correct ? "" : ", incorrectly"}
                </span>
              </button>
            );
          })}
        </div>
        {trial && (
          <div
            className="trial-panel"
            id="trial-panel"
            role="tabpanel"
            aria-labelledby={`tab-${trial.label}`}
          >
            <ol className="claims compact">
              {trial.draft.claims.map((c) => {
                const r = trial.review.rejected.find(
                  (x) => x.claim_id === c.id,
                );
                return (
                  <li key={c.id} data-rejected={r ? true : undefined}>
                    <p className="claim-section">{sentence(c.section)}</p>
                    <p className={`claim-text${r ? " struck" : ""}`}>
                      {c.text}
                    </p>
                    {r && (
                      <p className="claim-verdict">
                        Rejected as {r.reason.replace(/_/g, " ")}.{" "}
                        {r.correction}
                      </p>
                    )}
                  </li>
                );
              })}
            </ol>
            <p className="trial-foot">
              Review took {seconds(trial.latency_ms)}, including deterministic
              recomputation. Run{" "}
              <span className="code">{trial.run_id.slice(0, 8)}</span>.
            </p>
          </div>
        )}
      </div>
    </section>
  );
}

function Revision({ catalog }: { catalog: string[] }) {
  const id = recordFor(catalog, "intentionally-mutated-revision");
  const state = useAsync(
    () => (id ? api.recorded(id) : Promise.resolve(null)),
    [id],
  );
  if (!id || state.status !== "ready" || !state.data) return null;
  const r = state.data;
  const rejected = r.reviews?.flatMap((x) => x.rejected) ?? [];
  const final = r.reviews?.[r.reviews.length - 1];
  return (
    <section className="section revision" aria-labelledby="revision-title">
      <header className="section-head">
        <h2 id="revision-title">
          Caught, corrected, then released <Stamp kind="historical" />
        </h2>
        <p className="section-lede">
          A full JIP-20 investigation with one claim deliberately falsified
          before review. The agent had to repair its own report.
        </p>
      </header>
      <ol className="revision-steps">
        {rejected.map((x) => (
          <li key={x.claim_id} className="rev-reject">
            <p className="rev-step">Round 0, Astra</p>
            <blockquote className="struck">{x.rejected_claim.text}</blockquote>
            <p>
              Rejected as {x.reason.replace(/_/g, " ")}. {x.correction}
            </p>
          </li>
        ))}
        <li className="rev-rebuild">
          <p className="rev-step">Sol</p>
          <p>
            Rebuilt the report from recorded observations only, dropping the
            unsupported claim.
          </p>
        </li>
        {final && (
          <li className="rev-pass">
            <p className="rev-step">Round {final.round}, Astra</p>
            <p>
              Every claim accepted. Status{" "}
              {sentence(r.verification_status ?? r.status).toLowerCase()}.
            </p>
          </li>
        )}
      </ol>
      <a className="btn" href={href({ view: "investigations", id })}>
        Replay this investigation
      </a>
    </section>
  );
}

function Panel() {
  return (
    <section className="section" aria-labelledby="panel-title">
      <header className="section-head">
        <h2 id="panel-title">
          Measured on a frozen forty-report panel <Stamp kind="recorded" />
        </h2>
        <p className="section-lede">
          Ten valid reports and thirty mutated ones, frozen before scoring.
          Astra alone missed eleven mutations and Ultra missed nineteen.
          Deterministic rechecks caught all thirty. Neither model added
          another detection on this panel.
        </p>
      </header>
      <table className="ledger panel-table">
        <caption className="visually-hidden">
          Verification panel results
        </caption>
        <thead>
          <tr>
            <th scope="col">Configuration</th>
            <th scope="col">Valid reports accepted</th>
            <th scope="col">Mutated reports rejected</th>
          </tr>
        </thead>
        <tbody>
          {PANEL.map((p) => (
            <tr key={p.config}>
              <th scope="row">{p.config}</th>
              <td>
                <Tally n={p.valid} of={10} />
              </td>
              <td>
                <Tally n={p.invalid} of={30} />
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      <p className="source-note">
        Source:{" "}
        <a href="https://github.com/Asembris/PayDay/blob/main/docs/backend-hardening.md">
          backend hardening report
        </a>
        {" and "}<a href="https://github.com/Asembris/PayDay/blob/main/docs/nvidia.md">NVIDIA evaluation</a>, reproducible offline with{" "}
        <span className="code">scripts/summarize_panel.py</span>. Controls use
        canonical wording, so this does not measure open-ended paraphrase.
      </p>
    </section>
  );
}

function Tally({ n, of }: { n: number; of: number }) {
  return (
    <span className="tally">
      <span className="tally-marks" aria-hidden="true">
        {Array.from({ length: of }, (_, i) => (
          <span key={i} data-on={i < n || undefined} />
        ))}
      </span>
      <span className="num">
        {n} of {of}
      </span>
    </span>
  );
}
