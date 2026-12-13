import { useState, type CSSProperties } from "react";
import { api } from "../../api/client";
import type { CaseAudit, CaseSummary, FundingPlan } from "../../api/types";
import { date } from "../../lib/format";
import { href } from "../../lib/router";
import { useAsync } from "../../lib/useAsync";
import { useInView } from "../Engraving";
import { Stamp } from "../Provenance";
import { Loading, Problem, Verdict } from "../ui";
import "../../styles/docket.css";

interface Row {
  c: CaseSummary;
  audit: CaseAudit | null;
  plan: FundingPlan | null;
  record?: string;
}

async function loadDocket(): Promise<Row[]> {
  const [cases, catalog] = await Promise.all([api.cases(), api.recordedCatalog().catch(() => [] as string[])]);
  const rows = await Promise.all(
    cases.map(async (c) => {
      const [audit, plan] = await Promise.all([api.audit(c.id).catch(() => null), api.caseFunding(c.id).catch(() => null)]);
      const prefix = c.id.split("-")[0]!;
      return { c, audit, plan, record: catalog.find((id) => id.startsWith(prefix + "-")) };
    }),
  );
  return rows.sort((a, b) => new Date(a.c.as_of).getTime() - new Date(b.c.as_of).getTime());
}

function split(title: string): { jip: string; name: string } {
  const [jip = "", ...rest] = title.split(":");
  return {
    jip: jip.trim(),
    name: rest
      .join(":")
      .replace(/\s*\((historical replay|live, proposed)\)/, "")
      .trim(),
  };
}

/**
 * The docket as a timeline: each proposal is pinned to the date its assessment was frozen, so the
 * reader sees how far back the replays reach and that the last one was contemporary at capture.
 */
export function DocketTimeline() {
  const state = useAsync(loadDocket, []);
  const { ref, seen } = useInView<HTMLDivElement>("0px 0px -15% 0px");
  const [hover, setHover] = useState<string | null>(null);

  if (state.status === "loading") return <Loading what="governance cases" />;
  if (state.status === "error") return <Problem what="governance cases" error={state.error} />;
  const rows = state.data;
  const times = rows.map((r) => new Date(r.c.as_of).getTime());
  const first = Date.UTC(new Date(Math.min(...times)).getUTCFullYear(), 0, 1);
  const last = Date.UTC(new Date(Math.max(...times)).getUTCFullYear() + 1, 0, 1);
  const at = (t: number) => (t - first) / (last - first);
  const years: number[] = [];
  for (let y = new Date(first).getUTCFullYear(); y <= new Date(last).getUTCFullYear(); y++) years.push(y);

  return (
    <div className="docket-tl" ref={ref} data-inview={seen || undefined}>
      <div className="tl-axis" aria-hidden="true">
        <span className="tl-line" />
        {years.map((y) => (
          <span key={y} className="tl-year" style={{ left: `${at(Date.UTC(y, 0, 1)) * 100}%` }}>
            {y}
          </span>
        ))}
        {rows.map((r, i) => (
          <span
            key={r.c.id}
            className="tl-pin"
            data-mode={r.c.mode}
            data-hover={hover === r.c.id || undefined}
            style={{ left: `${at(times[i]!) * 100}%`, "--i": i } as CSSProperties}
          >
            <span className="tl-pin-label">{split(r.c.title).jip}</span>
          </span>
        ))}
      </div>
      <ol className="tl-cards">
        {rows.map((r, i) => {
          const { jip, name } = split(r.c.title);
          const issues = r.audit?.issues.length;
          return (
            <li
              key={r.c.id}
              className="tl-card"
              data-mode={r.c.mode}
              style={{ "--i": i } as CSSProperties}
              onMouseEnter={() => setHover(r.c.id)}
              onMouseLeave={() => setHover(null)}
              onFocusCapture={() => setHover(r.c.id)}
              onBlurCapture={() => setHover(null)}
            >
              <div className="tl-card-top">
                <span className="tl-jip">{jip}</span>
                <Stamp kind={r.c.mode === "replay" ? "historical" : "recorded"} />
              </div>
              <a className="tl-name" href={href({ view: "case", id: r.c.id })}>
                {name}
              </a>
              <p className="tl-date">Assessed as of {date(r.c.as_of)}</p>
              <div className="tl-verdict">{r.plan ? <Verdict value={r.plan.readiness} size="large" /> : "No funding plan"}</div>
              <p className="tl-audit" data-issues={issues || undefined}>
                <span className="tl-pips" aria-hidden="true">
                  {Array.from({ length: Math.min(issues ?? 0, 10) }, (_, k) => (
                    <span key={k} />
                  ))}
                </span>
                {issues === undefined ? "Audit unavailable" : issues === 0 ? "No blocking issues" : `${issues} blocking issues`}
              </p>
              <div className="tl-links">
                <a href={href({ view: "case", id: r.c.id })}>Case file</a>
                {r.record && <a href={href({ view: "investigations", id: r.record })}>Replay the investigation</a>}
              </div>
            </li>
          );
        })}
      </ol>
    </div>
  );
}
