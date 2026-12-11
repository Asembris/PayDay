import { api } from "../api/client";
import type { CaseAudit, DemoCase, FundingPlan } from "../api/types";
import { Cite, pick } from "../components/Evidence";
import { Stamp } from "../components/Provenance";
import { Loading, Problem, Verdict } from "../components/ui";
import { metaFor } from "../lib/catalog";
import {
  amount,
  date,
  dateTime,
  formatDecimal,
  sentence,
  short,
  slot,
  solscanTx,
} from "../lib/format";
import { href } from "../lib/router";
import { useAsync } from "../lib/useAsync";

export default function CaseView({ id }: { id: string }) {
  const state = useAsync(async () => {
    const [c, audit, plan, catalog] = await Promise.all([
      api.case(id),
      api.audit(id).catch(() => null),
      api.caseFunding(id).catch(() => null),
      api.recordedCatalog().catch(() => [] as string[]),
    ]);
    return { c, audit, plan, catalog };
  }, [id]);
  if (state.status === "loading") return <Loading what="the case file" />;
  if (state.status === "error")
    return <Problem what="the case file" error={state.error} />;
  return <CaseFile {...state.data} />;
}

function CaseFile({
  c,
  audit,
  plan,
  catalog,
}: {
  c: DemoCase;
  audit: CaseAudit | null;
  plan: FundingPlan | null;
  catalog: string[];
}) {
  const prefix = c.id.split("-")[0]!;
  const record = catalog.find(
    (r) => r.startsWith(prefix + "-") && metaFor(r).caseId === c.id,
  );
  const all = [...c.inputs.evidence, ...(c.ground_truth?.evidence ?? [])];
  const [jip, ...rest] = c.title.split(":");
  return (
    <div className="view case">
      <header className="view-head">
        <p className="view-stamps">
          <Stamp kind={c.mode === "replay" ? "historical" : "recorded"} />
        </p>
        <h1 className="display-s">
          <span className="case-jip">{jip}</span>
          {rest
            .join(":")
            .replace(/\s*\(.*\)\s*$/, "")
            .trim()}
        </h1>
        <p className="lede">{c.summary}</p>
        <p className="case-asof">
          Assessed as of {dateTime(c.inputs.as_of)},{" "}
          {slot(c.inputs.treasury.slot)}. Later facts are held out.
        </p>
        {record && (
          <a
            className="btn btn-primary"
            href={href({ view: "investigations", id: record })}
          >
            Replay the agent's investigation
          </a>
        )}
      </header>

      <div className="case-grid">
        <section className="section" aria-labelledby="ob-title">
          <h2 id="ob-title" className="sub-head">
            What the proposal obliges
          </h2>
          <ol className="obligations">
            {c.inputs.obligations.map((o) => {
              const ev = pick(all, o.evidence_ids);
              const issues =
                audit?.issues.filter((i) => i.obligation_id === o.id) ?? [];
              return (
                <li key={o.id} className="obligation">
                  <p className="ob-amount">
                    <span className="denomination num">
                      {formatDecimal(o.amount, 4)}
                    </span>{" "}
                    {o.denomination === "usd" ? "USD in " : ""}
                    {o.settlement_asset.symbol}
                  </p>
                  <p className="ob-title">{o.title}</p>
                  <dl className="facts">
                    <div>
                      <dt>Payee</dt>
                      <dd>
                        {o.payee.label}
                        {o.payee.address && (
                          <span className="code">
                            {" "}
                            {short(o.payee.address, 5, 5)}
                          </span>
                        )}
                      </dd>
                    </div>
                    <div>
                      <dt>Status</dt>
                      <dd>{sentence(o.status)}</dd>
                    </div>
                    {o.due_condition && (
                      <div>
                        <dt>Due</dt>
                        <dd>{o.due_condition}</dd>
                      </div>
                    )}
                    <div>
                      <dt>Pricing</dt>
                      <dd>{sentence(o.pricing_rule)}</dd>
                    </div>
                  </dl>
                  {issues.length > 0 && (
                    <ul className="issues">
                      {issues.map((i) => (
                        <li key={i.code}>
                          <strong>{sentence(i.code)}.</strong> {i.message}
                        </li>
                      ))}
                    </ul>
                  )}
                  <Cite title={`Sources for ${o.title}`} items={ev.items} />
                </li>
              );
            })}
          </ol>
          {audit && (
            <p className="audit-line">
              Audit:{" "}
              {audit.issues.length === 0
                ? "no blocking issues"
                : `${audit.issues.length} blocking issues`}
              , {audit.open_obligation_ids.length} open obligation
              {audit.open_obligation_ids.length === 1 ? "" : "s"}.
            </p>
          )}
        </section>

        <section className="section" aria-labelledby="plan-title">
          <h2 id="plan-title" className="sub-head">
            Payday's verdict at the cutoff
          </h2>
          {plan ? (
            <>
              <Verdict value={plan.readiness} size="large" />
              <ul className="legs">
                {plan.legs.map((l, i) => (
                  <li key={i}>
                    {l.action === "use_existing"
                      ? "Use"
                      : l.action === "swap"
                        ? "Swap"
                        : "Redeem"}{" "}
                    <span className="num">
                      {amount(l.source.raw, l.source.asset.decimals, 4)}
                    </span>{" "}
                    {l.source.asset.symbol}
                    {l.action !== "use_existing" && (
                      <>
                        {" "}
                        for at least{" "}
                        <span className="num">
                          {amount(
                            l.min_output.raw,
                            l.min_output.asset.decimals,
                            4,
                          )}
                        </span>{" "}
                        {l.min_output.asset.symbol}
                      </>
                    )}
                  </li>
                ))}
              </ul>
              {plan.shortfalls.length > 0 && (
                <p className="shortfall">
                  Short{" "}
                  {plan.shortfalls
                    .map(
                      (s) =>
                        `${amount(s.raw, s.asset.decimals, 4)} ${s.asset.symbol}`,
                    )
                    .join(", ")}
                </p>
              )}
              <p className="muted">{plan.assumptions.join(" ")}</p>
            </>
          ) : (
            <p>No funding plan for this case.</p>
          )}
        </section>

        {c.ground_truth && (
          <section className="section truth" aria-labelledby="truth-title">
            <h2 id="truth-title" className="sub-head">
              What actually happened{" "}
              <Stamp
                kind="historical"
                detail="Held out from the agent and the funding engine"
              />
            </h2>
            <ul className="outcomes">
              {c.ground_truth.outcomes.map((o) => (
                <li key={o.obligation_id}>
                  {o.executed_at ? (
                    <>
                      Executed {date(o.executed_at)}
                      {o.settled_amount && (
                        <>
                          ,{" "}
                          <span className="num">
                            {formatDecimal(o.settled_amount, 4)}
                          </span>{" "}
                          {o.settled_asset?.symbol}
                        </>
                      )}
                      {o.execution_signature && (
                        <>
                          {" "}
                          <a
                            href={solscanTx(o.execution_signature)}
                            target="_blank"
                            rel="noreferrer"
                          >
                            transaction
                          </a>
                        </>
                      )}
                    </>
                  ) : (
                    "Not executed"
                  )}
                </li>
              ))}
            </ul>
            <ul className="truth-findings">
              {c.ground_truth.findings.map((f) => (
                <li key={f}>{f}</li>
              ))}
            </ul>
          </section>
        )}
      </div>
    </div>
  );
}
