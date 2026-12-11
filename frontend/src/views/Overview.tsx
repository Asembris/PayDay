import { useState } from "react";
import { RisingWords } from "../components/Engraving";
import { DocketTimeline } from "../components/overview/DocketTimeline";
import { ProofPath } from "../components/overview/ProofPath";
import { TreasuryLedger } from "../components/overview/TreasuryLedger";
import { TreasurySeal } from "../components/overview/TreasurySeal";
import { ProvenanceKey } from "../components/Provenance";
import { Mark } from "../components/Shell";
import { FEATURED } from "../lib/catalog";
import { href } from "../lib/router";
import { useTreasury } from "../lib/treasury";
import "../styles/hero.css";

export function Overview() {
  const [showKey, setShowKey] = useState(false);
  // One focus shared by the seal and the ledger: hovering either lights the same holding in both.
  const [focus, setFocus] = useState<string | null>(null);
  const treasury = useTreasury();
  return (
    <div className="view overview">
      <section className="hero" aria-labelledby="hero-title">
        <div className="hero-copy">
          <h1 id="hero-title" className="display">
            <RisingWords text="Before a treasury pays, Payday proves it can." />
          </h1>
          <p className="lede hero-lede">
            An autonomous agent for Solana DAO treasuries. It reads governance and balances, prices them with CoinGecko,
            finds executable Jupiter routes, simulates the unsigned payment and has an independent model check every claim
            against the evidence. It never holds a key.
          </p>
          <div className="hero-actions">
            <a className="btn btn-primary" href={href({ view: "investigations", id: FEATURED })}>
              Watch an agent recover from a failed route
            </a>
            <a className="btn" href={href({ view: "funding" })}>
              Change the policy and replay funding
            </a>
          </div>
          <div className="hero-key">
            <button
              type="button"
              className="key-toggle"
              aria-expanded={showKey}
              aria-controls="prov-key"
              onClick={() => setShowKey((v) => !v)}
            >
              <Mark size={18} />
              <span className="key-toggle-text">
                <span data-show={!showKey || undefined}>How to read the provenance stamps</span>
                <span data-show={showKey || undefined}>Hide the provenance stamps</span>
              </span>
            </button>
            <div id="prov-key" className="prov-reveal" data-open={showKey || undefined} inert={!showKey || undefined}>
              <div className="prov-reveal-inner">
                <ProvenanceKey />
              </div>
            </div>
          </div>
        </div>
        <TreasurySeal state={treasury} focus={focus} onFocus={setFocus} />
      </section>

      <TreasuryLedger state={treasury} focus={focus} onFocus={setFocus} />

      <ProofPath />

      <section className="section" aria-labelledby="docket-title">
        <header className="section-head">
          <h2 id="docket-title">The governance docket</h2>
          <p className="section-lede">
            Four Jito proposals, each assessed only with what was knowable at its cutoff. What happened afterwards is held
            out and shown beside the verdict.
          </p>
        </header>
        <DocketTimeline />
      </section>
    </div>
  );
}
