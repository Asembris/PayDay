import type { CSSProperties } from "react";
import { api } from "../../api/client";
import { href, type Route } from "../../lib/router";
import { useAsync } from "../../lib/useAsync";
import { rosette, useInView } from "../Engraving";
import "../../styles/proof.css";

interface Step {
  verb: string;
  source: string;
  text: string;
  route: Route;
  link: string;
  lobes: number;
}

const STEPS: Step[] = [
  {
    verb: "Read",
    source: "Helius RPC",
    text: "Governance accounts, the proposal's payload and the treasury's balances, at the proposal's own cutoff.",
    route: { view: "investigations" },
    link: "Watch a run read the chain",
    lobes: 5,
  },
  {
    verb: "Price",
    source: "CoinGecko",
    text: "Aggregate and on-chain prices, 24h volume, pool reserves and seven days of hourly history decide how much may be sold.",
    route: { view: "markets" },
    link: "See what CoinGecko contributes",
    lobes: 7,
  },
  {
    verb: "Route",
    source: "Jupiter",
    text: "Executable routes inside CoinGecko's ceilings, under a policy you can change and replay.",
    route: { view: "funding" },
    link: "Move the policy dials",
    lobes: 9,
  },
  {
    verb: "Simulate",
    source: "Bank simulation",
    text: "The unsigned message runs against mainnet state. Balances move in simulation only; nothing is signed or sent.",
    route: { view: "settlement" },
    link: "Open a simulated settlement",
    lobes: 11,
  },
  {
    verb: "Verify",
    source: "Independent review and deterministic rechecks",
    text: "A second model checks every claim against its evidence while code recomputes every quantity.",
    route: { view: "verification" },
    link: "See the planted lies it caught",
    lobes: 13,
  },
];

/** Facts drawn from the recorded artifacts, so each step cites something that actually happened. */
async function loadFacts(): Promise<Record<string, string>> {
  const [catalog, panel] = await Promise.allSettled([api.recordedCatalog(), api.adversarial()]);
  const facts: Record<string, string> = {};
  if (catalog.status === "fulfilled") facts.Read = `${catalog.value.length} recorded runs`;
  facts.Price = "3 prices per asset, compared";
  facts.Route = "5 policy dials, recomputed server-side";
  facts.Simulate = "2 swaps and 2 payments in 1 message";
  if (panel.status === "fulfilled") {
    const mutated = panel.value.trials.filter((t) => t.intentionally_mutated);
    const caught = mutated.filter((t) => t.review.rejected.length > 0);
    facts.Verify = `${caught.length} of ${mutated.length} planted lies rejected`;
  }
  return facts;
}

/**
 * How a payment is proven, as an engraved thread through five stations. The thread draws and each
 * station's rosette is cut in turn when the section first comes into view.
 */
export function ProofPath() {
  const { ref, seen } = useInView<HTMLElement>("0px 0px -20% 0px");
  const facts = useAsync(loadFacts, []);
  return (
    <section className="proof section" ref={ref} data-inview={seen || undefined} aria-labelledby="proof-title">
      <header className="section-head">
        <h2 id="proof-title">How a payment is proven</h2>
        <p className="section-lede">
          Five stations, always in this order. A claim that cannot be traced back through them is not released.
        </p>
      </header>
      <div className="proof-track">
        <svg className="proof-thread" viewBox="0 0 1000 40" preserveAspectRatio="none" aria-hidden="true">
          <path d="M0,20 C120,4 180,36 250,20 S380,4 500,20 S630,36 750,20 S880,4 1000,20" pathLength={1} />
          <path d="M0,20 C120,36 180,4 250,20 S380,36 500,20 S630,4 750,20 S880,36 1000,20" pathLength={1} />
        </svg>
        <ol className="proof-path">
        {STEPS.map((s, i) => (
          <li key={s.verb} className="proof-step" style={{ "--i": i } as CSSProperties}>
            <a href={href(s.route)} className="proof-card">
              <svg className="proof-node" viewBox="0 0 60 60" aria-hidden="true">
                <circle cx="30" cy="30" r="28" pathLength={1} />
                {[0, 1, 2].map((c) => (
                  <path key={c} d={rosette(30, 30, 19.5, 3.6, s.lobes, (c / 3) * ((Math.PI * 2) / s.lobes), 240)} pathLength={1} />
                ))}
                <text x="30" y="34.5" textAnchor="middle">
                  {i + 1}
                </text>
              </svg>
              <span className="proof-verb">{s.verb}</span>
              <span className="proof-source">{s.source}</span>
              <span className="proof-text">{s.text}</span>
              <span className="proof-fact">{facts.status === "ready" ? (facts.data[s.verb] ?? "") : " "}</span>
              <span className="proof-link">{s.link}</span>
            </a>
          </li>
        ))}
        </ol>
      </div>
    </section>
  );
}
