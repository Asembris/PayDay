import type { CaseAudit, CaseSummary } from "./types";

async function getJson<T>(path: string): Promise<T> {
  const res = await fetch(path, { headers: { Accept: "application/json" } });
  if (!res.ok) throw new Error(`${path} failed with ${res.status}`);
  return (await res.json()) as T;
}

export const api = {
  cases: () => getJson<CaseSummary[]>("/api/cases"),
  audit: (id: string) => getJson<CaseAudit>(`/api/cases/${encodeURIComponent(id)}/audit`),
};
