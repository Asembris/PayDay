import type { ReactNode } from "react";
import { readinessLabel } from "../lib/format";

export function Loading({ what }: { what: string }) {
  return (
    <p className="loading" role="status">
      <span className="loading-mark" aria-hidden="true" />
      Reading {what}…
    </p>
  );
}

export function Problem({ error, what, retry }: { error: string; what: string; retry?: () => void }) {
  return (
    <div className="problem" role="alert">
      <p>
        <strong>Could not load {what}.</strong> {error}
      </p>
      {error.includes(" 50") && <p>Start the backend with <code>uv run uvicorn payday.main:app</code> and reload.</p>}
      {retry && (
        <button type="button" className="btn" onClick={retry}>
          Try again
        </button>
      )}
    </div>
  );
}

export const TONE: Record<string, "pass" | "warn" | "fail" | "neutral"> = {
  ready: "pass",
  ready_with_swap: "pass",
  ready_with_redemption: "pass",
  ready_at_cutoff: "pass",
  verified_simulation: "pass",
  verified: "pass",
  at_risk: "warn",
  undetermined: "warn",
  unverified: "neutral",
  escalated: "warn",
  insufficient: "fail",
  blocked: "fail",
};

export function Verdict({ value, size }: { value: string; size?: "large" }) {
  return (
    <span className={`verdict verdict-${TONE[value] ?? "neutral"}${size ? " verdict-large" : ""}`}>{readinessLabel(value)}</span>
  );
}

export function Figure({ label, children, note }: { label: string; children: ReactNode; note?: ReactNode }) {
  return (
    <div className="figure">
      <dt>{label}</dt>
      <dd>
        <span className="figure-value">{children}</span>
        {note && <span className="figure-note">{note}</span>}
      </dd>
    </div>
  );
}

export function SectionHead({ id, title, children }: { id?: string; title: string; children?: ReactNode }) {
  return (
    <header className="section-head">
      <h2 id={id}>{title}</h2>
      {children && <div className="section-lede">{children}</div>}
    </header>
  );
}
