import { useEffect, useState } from "react";
import { api } from "./api/client";
import type { CaseAudit, CaseSummary } from "./api/types";

// M1 shell: lists the evidence-backed demo cases and their blocking audit issues.
export function App() {
  const [cases, setCases] = useState<CaseSummary[] | null>(null);
  const [audits, setAudits] = useState<Record<string, CaseAudit>>({});
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api
      .cases()
      .then(async (list) => {
        setCases(list);
        const results = await Promise.all(list.map((c) => api.audit(c.id)));
        setAudits(Object.fromEntries(results.map((a) => [a.case_id, a])));
      })
      .catch((e: unknown) => setError(e instanceof Error ? e.message : String(e)));
  }, []);

  return (
    <main style={{ fontFamily: "system-ui, sans-serif", maxWidth: 880, margin: "2rem auto" }}>
      <h1>Payday</h1>
      <p>Treasury payment readiness, grounded in on-chain evidence. Read-only.</p>
      {error && <p role="alert">Backend unavailable: {error}</p>}
      {!cases && !error && <p>Loading cases…</p>}
      <ul>
        {cases?.map((c) => {
          const issues = audits[c.id]?.issues.length;
          return (
            <li key={c.id}>
              <strong>{c.title}</strong> <span>({c.mode})</span>
              {issues !== undefined && (
                <span> — {issues === 0 ? "no blocking issues" : `${issues} blocking issues`}</span>
              )}
            </li>
          );
        })}
      </ul>
    </main>
  );
}
