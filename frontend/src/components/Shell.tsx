import type { ReactNode } from "react";
import { href, type Route } from "../lib/router";

const NAV: { route: Route; label: string }[] = [
  { route: { view: "overview" }, label: "Overview" },
  { route: { view: "investigations" }, label: "Investigations" },
  { route: { view: "funding" }, label: "Funding" },
  { route: { view: "settlement" }, label: "Settlement" },
  { route: { view: "verification" }, label: "Verification" },
  { route: { view: "markets" }, label: "Markets" },
];

function rosettePath(r: number, a: number, k: number, phase: number): string {
  const pts: string[] = [];
  for (let i = 0; i <= 240; i++) {
    const t = (i / 240) * Math.PI * 2;
    const rr = r + a * Math.sin(k * t + phase);
    pts.push(`${(16 + rr * Math.cos(t)).toFixed(2)},${(16 + rr * Math.sin(t)).toFixed(2)}`);
  }
  return "M" + pts.join("L") + "Z";
}

/** The mark: a small engraved rosette, drawn from the same curve family as the 3D seals. */
export function Mark({ size = 28 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 32 32" aria-hidden="true" className="mark">
      {Array.from({ length: 7 }, (_, i) => (
        <path key={i} d={rosettePath(9, 3.2, 7, (i / 7) * ((Math.PI * 2) / 7))} />
      ))}
      <circle cx="16" cy="16" r="14.6" />
    </svg>
  );
}

export function CoinGeckoCredit({ compact }: { compact?: boolean }) {
  return (
    <a className={`gecko-credit${compact ? " compact" : ""}`} href="https://www.coingecko.com/en/api" target="_blank" rel="noreferrer">
      <span className="gecko-dot" aria-hidden="true" />
      Price and market data powered by CoinGecko API
    </a>
  );
}

export function Shell({ route, children }: { route: Route; children: ReactNode }) {
  const active = route.view === "case" ? "overview" : route.view;
  return (
    <div className="shell">
      <a className="skip-link" href="#main">
        Skip to content
      </a>
      <header className="masthead">
        <a className="brand" href="#/" aria-label="Payday overview">
          <Mark />
          <span className="brand-word">Payday</span>
        </a>
        <nav aria-label="Primary">
          <ul className="nav">
            {NAV.map((n) => (
              <li key={n.label}>
                <a href={href(n.route)} aria-current={active === n.route.view ? "page" : undefined}>
                  {n.label}
                </a>
              </li>
            ))}
          </ul>
        </nav>
        <p className="masthead-note">Read-only. Never signs, never broadcasts.</p>
      </header>
      <main id="main" tabIndex={-1}>
        {children}
      </main>
      <footer className="colophon">
        <div>
          <p className="colophon-title">
            <Mark size={20} /> Payday
          </p>
          <p>
            An autonomous payment-readiness agent for Solana DAO treasuries. Built for the CoinGecko × Superteam Long
            Tail hackathon, AI Agents track.
          </p>
        </div>
        <div>
          <CoinGeckoCredit />
          <p>
            Treasury and simulation reads via Helius RPC. Executable routes via Jupiter. Planner and verifier models via
            OpenAI. Every figure links to its source.
          </p>
        </div>
      </footer>
    </div>
  );
}
