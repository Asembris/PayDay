import { useMemo, useRef, useState } from "react";
import { api } from "../api/client";
import type { MultiswapRecord, SimulationCheck } from "../api/types";
import { Cite, pick } from "../components/Evidence";
import { EffectsTable } from "../components/Effects";
import { Stamp } from "../components/Provenance";
import { Stage } from "../components/Stage";
import { Loading, Problem, Verdict } from "../components/ui";
import { amount, dateTime, short, slot } from "../lib/format";
import { MINTS } from "../lib/assets";
import { useAsync } from "../lib/useAsync";
import {
  flowScene,
  type FlowController,
  type FlowSpec,
} from "../three/flowScene";
import { ViewHead } from "../components/Engraving";

const COLOR: Record<string, string> = {
  USDC: "#2a6a86",
  JTO: "#2e6b5b",
  JitoSOL: "#a8863a",
};

function spec(record: MultiswapRecord): FlowSpec {
  const legs = record.prepared.plan.legs;
  const obligations = record.funding.inputs.obligations;
  const nodes = legs.map((l, i) => ({
    id: l.source.asset.symbol,
    x: 0.1,
    y: 0.2 + i * 0.3,
    r: 24,
    color: COLOR[l.source.asset.symbol] ?? "#1a2a33",
  }));
  nodes.push({
    id: "message",
    x: 0.5,
    y: 0.5,
    r: 46,
    color: "#1a2a33",
    lobes: 24,
  } as (typeof nodes)[number]);
  obligations.forEach((o, i) =>
    nodes.push({ id: o.id, x: 0.9, y: 0.3 + i * 0.4, r: 22, color: "#2a6a86" }),
  );
  return {
    nodes,
    links: [
      ...legs.map((l) => ({
        id: l.source.asset.symbol,
        from: l.source.asset.symbol,
        to: "message",
        strands: l.action === "use_existing" ? 2 : 5,
        kind:
          l.action === "use_existing"
            ? ("existing" as const)
            : ("swap" as const),
      })),
      ...obligations.map((o) => ({
        id: o.id,
        from: "message",
        to: o.id,
        strands: Number(o.amount) >= 50 ? 6 : 4,
        kind: "payment" as const,
      })),
    ],
  };
}

export default function Settlement() {
  const state = useAsync(async () => {
    const [ok, blocked] = await Promise.all([
      api.multiswap(),
      api.multiswapBlocked().catch(() => null),
    ]);
    return { ok, blocked };
  }, []);
  if (state.status === "loading")
    return <Loading what="the settlement receipt" />;
  if (state.status === "error")
    return <Problem what="the settlement receipt" error={state.error} />;
  return <Receipt record={state.data.ok} blocked={state.data.blocked} />;
}

function Receipt({
  record,
  blocked,
}: {
  record: MultiswapRecord;
  blocked: Awaited<ReturnType<typeof api.multiswapBlocked>> | null;
}) {
  const check = record.simulation.checks[0] as SimulationCheck;
  const plan = record.prepared.plan;
  const draft = record.prepared.drafts[0];
  const flow = useRef<Partial<FlowController>>({}).current;
  const [focus, setFocus] = useState<string | null>(null);
  const flowSpec = useMemo(() => spec(record), [record]);
  const labels = useMemo(() => {
    const out: Record<string, string> = {};
    const fx = check.effects;
    if (!fx) return out;
    for (const b of fx.balances) {
      if (b.asset === "SOL") out[b.account] = "Treasury, pays fee and rent";
      else if (BigInt(b.pre_raw) === 0n && BigInt(b.post_raw) > 0n) {
        const ob = record.funding.inputs.obligations.find(
          (o) => BigInt(b.post_raw) === BigInt(Number(o.amount) * 1e6),
        );
        out[b.account] = ob
          ? `${ob.payee.label}, ${short(ob.payee.address)}`
          : "Recipient";
      } else out[b.account] = `Treasury ${b.asset} account`;
    }
    return out;
  }, [check, record]);
  const evidence = pick(
    [
      ...record.funding.inputs.evidence,
      ...record.funding.markets.flatMap((m) => [
        ...m.current.evidence,
        m.history.evidence,
      ]),
    ],
    plan.evidence_ids,
  );
  const logs = check.simulation?.logs ?? [];
  const programs = [
    ...new Set(
      logs
        .map((l) => /^Program (\w+) invoke/.exec(l)?.[1])
        .filter((x): x is string => !!x),
    ),
  ];

  return (
    <div className="view settlement">
      <ViewHead
        title="Two payments, two swaps, one atomic message"
        lobes={6}
        stamps={
          <>
            <Stamp kind="hypothetical" />
            <Stamp
              kind="simulated"
              detail="One unsigned versioned message simulated against mainnet bank state; signature verification disabled"
            />
          </>
        }
      >
        <p className="lede">
          Payday's hardening demo funds 100 USDC owed to two hypothetical
          recipients from the Jito treasury. The treasury holds 4 USDC, so the
          engine sells JTO and JitoSOL through Jupiter and pays both recipients
          in a single versioned message that either settles completely or not at
          all. The message was simulated, not signed.
        </p>
      </ViewHead>

      <section className="receipt" aria-labelledby="receipt-title">
        <Stage
          className="flow-stage flow-wide"
          build={flowScene(flowSpec, flow)}
          deps={[record]}
        >
          <ul className="flow-labels" aria-hidden="true">
            {flowSpec.nodes.map((n) => {
              const leg = plan.legs.find((l) => l.source.asset.symbol === n.id);
              const ob = record.funding.inputs.obligations.find(
                (o) => o.id === n.id,
              );
              return (
                <li
                  key={n.id}
                  style={{
                    left: `${n.x * 100}%`,
                    top: `calc(${n.y * 100}% + ${n.r + 10}px)`,
                  }}
                >
                  {leg
                    ? `${amount(leg.source.raw, leg.source.asset.decimals, 4)} ${n.id}`
                    : ob
                      ? `${ob.amount} USDC to ${short(ob.payee.address)}`
                      : "Atomic message"}
                </li>
              );
            })}
          </ul>
        </Stage>

        <div className="receipt-grid">
          <div className="receipt-card">
            <h2 id="receipt-title" className="receipt-title">
              Simulation receipt
            </h2>
            <dl className="facts">
              <div>
                <dt>Funding verdict</dt>
                <dd>
                  <Verdict value={plan.readiness} />
                </dd>
              </div>
              <div>
                <dt>Bank slot</dt>
                <dd className="num">
                  {slot(check.simulation?.slot).replace("slot ", "")}
                </dd>
              </div>
              <div>
                <dt>Compute</dt>
                <dd className="num">
                  {check.simulation?.units_consumed.toLocaleString("en-US")}{" "}
                  units
                </dd>
              </div>
              <div>
                <dt>Simulation error</dt>
                <dd>
                  {check.simulation?.error
                    ? String(check.simulation.error)
                    : "None"}
                </dd>
              </div>
              <div>
                <dt>Signed</dt>
                <dd>No</dd>
              </div>
              <div>
                <dt>Broadcast</dt>
                <dd>No</dd>
              </div>
            </dl>
            {draft && (
              <p className="digest">
                Message digest{" "}
                <span className="code">
                  {String(draft.id ?? draft.message_sha256 ?? "").slice(0, 16)}…
                </span>
                <br />
                Fee payer{" "}
                <span className="code">
                  {short(String(draft.fee_payer ?? ""), 6, 6)}
                </span>
                , authority{" "}
                {String(draft.authority ?? "governance").replace(/_/g, " ")}
              </p>
            )}
            <Cite title="Evidence for the funded plan" items={evidence.items}>
              Inspect {evidence.items.length} sources
            </Cite>
          </div>

          <div className="receipt-card">
            <h3 className="receipt-title">Swaps inside the message</h3>
            <ul className="swap-list">
              {(check.effects?.swaps ?? []).map((s) => {
                const sym = MINTS[s.source_mint] ?? short(s.source_mint);
                return (
                  <li
                    key={s.quote_id}
                    onPointerEnter={() => {
                      setFocus(sym);
                      flow.setFocus?.(sym);
                    }}
                    onPointerLeave={() => {
                      setFocus(null);
                      flow.setFocus?.(null);
                    }}
                    data-focus={focus === sym || undefined}
                  >
                    <p className="swap-pair">
                      <span
                        className="swatch"
                        style={{ background: COLOR[sym] }}
                        aria-hidden="true"
                      />
                      {amount(s.input_raw, 9, 6)} {sym}
                    </p>
                    <p className="swap-out num">
                      {amount(s.output_raw, 6)} USDC received
                      <span className="muted">
                        , minimum {amount(s.minimum_raw, 6)}
                      </span>
                    </p>
                  </li>
                );
              })}
            </ul>
            <p className="receipt-note">
              Output exceeded the guaranteed minimum on both routes. Rent covers
              recipient token accounts created in the same message.
            </p>
          </div>
        </div>

        <EffectsTable check={check} labels={labels} />

        <details className="logs">
          <summary>
            Program logs, {logs.length} lines across {programs.length} programs
          </summary>
          <ol>
            {logs.map((l, i) => (
              <li key={i} className="code">
                {l}
              </li>
            ))}
          </ol>
        </details>
      </section>

      {blocked && (
        <section
          className="section blocked-capture"
          aria-labelledby="blocked-title"
        >
          <header className="section-head">
            <h2 id="blocked-title">
              The capture that was refused <Stamp kind="blocked" />
            </h2>
            <p className="section-lede">
              The first attempt at the same demo, captured{" "}
              {dateTime(blocked.funding.inputs.as_of)}. Every quote failed the
              observation-age policy, so the engine would not count them and the
              plan stopped at <Verdict value={blocked.plan.readiness} />. Payday
              kept the rejection rather than retrying with looser rules.
            </p>
          </header>
          <ul className="refusals">
            {blocked.plan.findings
              .filter((f) => !f.passed)
              .map((f, i) => (
                <li key={i}>
                  <span className="code">
                    {f.rule.startsWith("liquidity_api")
                      ? short(f.rule, 18, 4)
                      : f.rule}
                  </span>{" "}
                  {f.detail}
                </li>
              ))}
          </ul>
        </section>
      )}
    </div>
  );
}
