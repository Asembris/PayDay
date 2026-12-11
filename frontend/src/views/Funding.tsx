import { useEffect, useMemo, useRef, useState } from "react";
import { api, type PolicyParams } from "../api/client";
import type { FundingCapture, FundingPlan } from "../api/types";
import { Cite, pick } from "../components/Evidence";
import { Stamp } from "../components/Provenance";
import { CoinGeckoCredit } from "../components/Shell";
import { Stage } from "../components/Stage";
import { Loading, Problem, Verdict } from "../components/ui";
import {
  amount,
  dateTime,
  percentOfFraction,
  roundDecimal,
  usd,
} from "../lib/format";
import { useAsync } from "../lib/useAsync";
import {
  flowScene,
  type FlowController,
  type FlowLink,
  type FlowNode,
  type FlowSpec,
} from "../three/flowScene";
import { ViewHead } from "../components/Engraving";

interface Dial {
  key: keyof PolicyParams;
  label: string;
  help: string;
  stops: string[];
  format: (v: string) => string;
}

const share = (v: string) => percentOfFraction(v);

const DIALS: Dial[] = [
  {
    key: "max_daily_volume_share",
    label: "Share of CoinGecko 24h volume",
    help: "A conversion may use at most this share of the asset's on-chain 24h trading volume reported by CoinGecko.",
    stops: [
      "0.00001",
      "0.00003",
      "0.0001",
      "0.0003",
      "0.001",
      "0.003",
      "0.01",
      "0.03",
      "0.1",
    ],
    format: share,
  },
  {
    key: "max_pool_reserve_share",
    label: "Share of CoinGecko pool reserves",
    help: "A conversion may take at most this share of the deepest pool's reserves reported by CoinGecko.",
    stops: [
      "0.00001",
      "0.00003",
      "0.0001",
      "0.0003",
      "0.001",
      "0.003",
      "0.01",
      "0.03",
      "0.1",
    ],
    format: share,
  },
  {
    key: "max_share_of_holding_sold",
    label: "Share of a holding that may be sold",
    help: "Limits how much of any one treasury position the plan may convert.",
    stops: [
      "0.00001",
      "0.0001",
      "0.001",
      "0.01",
      "0.05",
      "0.1",
      "0.25",
      "0.5",
      "1",
    ],
    format: share,
  },
  {
    key: "max_price_impact",
    label: "Maximum price impact",
    help: "Jupiter's reported price impact for a route must not exceed this.",
    stops: [
      "0",
      "0.00005",
      "0.0001",
      "0.0003",
      "0.001",
      "0.003",
      "0.01",
      "0.03",
      "0.1",
    ],
    format: share,
  },
  {
    key: "max_market_deviation",
    label: "Agreement between price sources",
    help: "CoinGecko aggregate, CoinGecko on-chain and Jupiter prices must agree within this tolerance.",
    stops: ["0.0001", "0.0005", "0.001", "0.005", "0.01", "0.03", "0.1", "0.3"],
    format: share,
  },
];

const AMOUNTS = ["5", "37.25", "100", "146", "250", "1000"];

type Values = Record<string, string>;

function defaults(cap: FundingCapture): Values {
  const p = cap.policy;
  return {
    amount: "100",
    max_daily_volume_share: String(p.max_daily_volume_share),
    max_pool_reserve_share: String(p.max_pool_reserve_share),
    max_share_of_holding_sold: String(p.max_share_of_holding_sold),
    max_price_impact: String(p.max_price_impact),
    max_market_deviation: String(p.max_market_deviation),
  };
}

interface Quote {
  quote: {
    input: { asset: { symbol: string; decimals: number }; raw: number };
    min_output: { raw: number };
    price_impact: string;
    route: { swap: { label: string } }[];
  };
  evidence: { id: string };
}

const SYMBOL_COLOR: Record<string, string> = {
  USDC: "#2a6a86",
  SOL: "#1a2a33",
  JitoSOL: "#a8863a",
  JTO: "#2e6b5b",
};

/** Build the flow drawing from the engine's own plan: every quote is a candidate; only selected legs carry value. */
function flowFromPlan(plan: FundingPlan, quotes: Quote[]): FlowSpec {
  const sources = ["USDC", "SOL", "JitoSOL"];
  const nodes: FlowNode[] = sources.map((s, i) => ({
    id: s,
    x: 0.12,
    y: 0.2 + i * 0.3,
    r: 26,
    color: SYMBOL_COLOR[s]!,
  }));
  nodes.push({
    id: "payment",
    x: 0.56,
    y: 0.5,
    r: 40,
    color: "#1a2a33",
    lobes: 18,
  });
  nodes.push({
    id: "payee",
    x: 0.9,
    y: 0.5,
    r: 22,
    color: "#2a6a86",
    lobes: 9,
  });
  const legs = new Set(
    plan.legs.map((l) => l.quote_evidence_id).filter(Boolean),
  );
  // A quote is drawn as cancelled only when a policy rule, not mere non-selection, excluded it.
  const failed = new Set<string>();
  for (const f of plan.findings) {
    if (f.passed || f.rule === "route_overlap" || f.rule === "coverage")
      continue;
    if (f.rule.startsWith("liquidity_api")) {
      if (f.detail !== "unused after bounded allocation search")
        failed.add(f.rule);
    } else
      for (const m of f.detail.matchAll(/liquidity_api\.[0-9a-f]+/g))
        failed.add(m[0]);
  }
  const links: FlowLink[] = [];
  const strands = (raw: string | number, d: number) =>
    Math.max(
      1,
      Math.min(9, Math.round(Math.log10(1 + Number(raw) / 10 ** d) * 3)),
    );
  for (const leg of plan.legs) {
    const s = leg.source.asset.symbol;
    links.push({
      id: leg.quote_evidence_id ?? `existing-${s}`,
      from: s === "wSOL" ? "SOL" : s,
      to: "payment",
      strands: strands(leg.min_output.raw, leg.min_output.asset.decimals),
      kind: leg.action === "use_existing" ? "existing" : "swap",
    });
  }
  const seen = new Set<string>();
  for (const q of quotes) {
    const sym = q.quote.input.asset.symbol;
    if (legs.has(q.evidence.id) || seen.has(sym)) continue;
    if (
      failed.has(q.evidence.id) &&
      !plan.legs.some((l) => l.source.asset.symbol === sym)
    ) {
      seen.add(sym);
      links.push({
        id: q.evidence.id,
        from: sym,
        to: "payment",
        strands: 2,
        kind: "rejected",
      });
    }
  }
  if (plan.readiness.startsWith("ready")) {
    const req = plan.requirements[0];
    links.push({
      id: "pay",
      from: "payment",
      to: "payee",
      strands: req ? strands(req.raw, req.asset.decimals) : 4,
      kind: "payment",
    });
  }
  return { nodes, links };
}

function ceilingOf(plan: FundingPlan, quoteId: string): string | null {
  for (const f of plan.findings) {
    const m = new RegExp(
      `${quoteId.replace(".", "\\.")}: \\w+ volume/pool cap USD ([0-9.]+)`,
    ).exec(f.detail);
    if (m) return m[1]!;
  }
  return null;
}

export default function Funding() {
  const cap = useAsync(() => api.fundingCapture(), []);
  if (cap.status === "loading") return <Loading what="the funding capture" />;
  if (cap.status === "error")
    return <Problem what="the funding capture" error={cap.error} />;
  return <PolicyBench capture={cap.data} />;
}

function PolicyBench({ capture }: { capture: FundingCapture }) {
  const base = useMemo(() => defaults(capture), [capture]);
  const [values, setValues] = useState<Values>(base);
  const [plan, setPlan] = useState<FundingPlan | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [pending, setPending] = useState(false);
  const flow = useRef<Partial<FlowController>>({}).current;
  const quotes = capture.quotes as Quote[];

  useEffect(() => {
    const ctl = new AbortController();
    setPending(true);
    const t = window.setTimeout(() => {
      const params: PolicyParams = { amount: values.amount };
      for (const d of DIALS)
        if (values[d.key] !== base[d.key]) params[d.key] = values[d.key];
      api
        .fundingPlan(params, ctl.signal)
        .then((p) => {
          setPlan(p);
          setError(null);
        })
        .catch((e: unknown) => {
          if (!ctl.signal.aborted)
            setError(e instanceof Error ? e.message : String(e));
        })
        .finally(() => !ctl.signal.aborted && setPending(false));
    }, 160);
    return () => {
      ctl.abort();
      window.clearTimeout(t);
    };
  }, [values, base]);

  const changed =
    DIALS.filter((d) => values[d.key] !== base[d.key]).length +
    (values.amount !== base.amount ? 1 : 0);
  const spec = useMemo(
    () => (plan ? flowFromPlan(plan, quotes) : null),
    [plan, quotes],
  );
  const specKey = spec
    ? spec.links.map((l) => `${l.id}:${l.kind}:${l.strands}`).join("|")
    : "";
  const evidence = plan
    ? pick(
        [
          ...capture.inputs.evidence,
          ...capture.markets.flatMap((m) => [
            ...m.current.evidence,
            m.history.evidence,
            ...(m.pool_evidence ? [m.pool_evidence] : []),
          ]),
        ],
        plan.evidence_ids,
      )
    : null;

  const failures = useMemo(() => {
    const groups = new Map<string, string[]>();
    for (const f of plan?.findings ?? []) {
      if (f.passed || f.detail === "unused after bounded allocation search")
        continue;
      const key = f.rule.startsWith("liquidity_api") ? f.detail : f.rule;
      groups.set(key, [...(groups.get(key) ?? []), f.detail]);
    }
    return [...groups];
  }, [plan]);

  return (
    <div className="view funding">
      <ViewHead
        title="Funding under your policy"
        lobes={5}
        stamps={
          <>
            <Stamp
              kind="recorded"
              detail={`Captured ${dateTime(capture.inputs.as_of)}; replayed offline`}
            />
            <Stamp kind="hypothetical" />
          </>
        }
      >
        <p className="lede">
          A hypothetical USDC payment from the Jito DAO treasury, evaluated by
          Payday's deterministic funding engine against a frozen capture of
          balances, CoinGecko markets and Jupiter quotes. Move a dial and the
          server recomputes the plan. Nothing here is executable or signed.
        </p>
      </ViewHead>

      <div className="bench">
        <form
          className="dials"
          aria-label="Funding policy"
          onSubmit={(e) => e.preventDefault()}
        >
          <div
            className="dial dial-amount"
            role="group"
            aria-labelledby="amount-legend"
          >
            <p id="amount-legend" className="dial-legend">
              Payment
            </p>
            <div className="amount-row">
              <label htmlFor="amount" className="visually-hidden">
                Amount in USDC
              </label>
              <input
                id="amount"
                className="amount-input num"
                inputMode="decimal"
                value={values.amount}
                onChange={(e) => {
                  const v = e.target.value.replace(/[^0-9.]/g, "");
                  setValues((s) => ({ ...s, amount: v }));
                }}
                aria-describedby="amount-help"
              />
              <span className="amount-unit">USDC</span>
            </div>
            <div className="chips" role="group" aria-label="Amount presets">
              {AMOUNTS.map((a) => (
                <button
                  key={a}
                  type="button"
                  aria-pressed={values.amount === a}
                  onClick={() => setValues((s) => ({ ...s, amount: a }))}
                >
                  {a}
                </button>
              ))}
            </div>
            <p id="amount-help" className="dial-help">
              Between 0.000001 and 1,000 USDC. The treasury holds{" "}
              {amount(4000000, 6)} USDC, so most amounts need a conversion.
            </p>
          </div>

          {DIALS.map((d) => {
            const v = values[d.key]!;
            const idx = Math.max(
              0,
              d.stops.findIndex((s) => Number(s) >= Number(v)),
            );
            const isDefault = v === base[d.key];
            return (
              <div key={d.key} className="dial">
                <div className="dial-head">
                  <label htmlFor={`dial-${d.key}`}>{d.label}</label>
                  <output htmlFor={`dial-${d.key}`} className="num">
                    {d.format(v)}
                  </output>
                </div>
                <input
                  id={`dial-${d.key}`}
                  type="range"
                  min={0}
                  max={d.stops.length - 1}
                  step={1}
                  value={idx}
                  aria-valuetext={d.format(v)}
                  aria-describedby={`help-${d.key}`}
                  style={
                    {
                      "--fill": `${(idx / (d.stops.length - 1)) * 100}%`,
                    } as React.CSSProperties
                  }
                  onChange={(e) =>
                    setValues((s) => ({
                      ...s,
                      [d.key]: d.stops[Number(e.target.value)]!,
                    }))
                  }
                />
                <p id={`help-${d.key}`} className="dial-help">
                  {d.help}{" "}
                  {isDefault ? (
                    "Recorded policy value."
                  ) : (
                    <>Recorded policy: {d.format(base[d.key]!)}.</>
                  )}
                </p>
              </div>
            );
          })}
          <button
            type="button"
            className="btn"
            disabled={!changed}
            onClick={() => setValues(base)}
          >
            Restore the recorded policy
          </button>
        </form>

        <section
          className="bench-result"
          aria-labelledby="plan-title"
          aria-busy={pending}
        >
          <header className="plan-head">
            <h2 id="plan-title" className="visually-hidden">
              Funding plan
            </h2>
            {plan && <Verdict value={plan.readiness} size="large" />}
            <span className="plan-status" role="status">
              {pending
                ? "Recomputing…"
                : error
                  ? ""
                  : changed
                    ? `${changed} change${changed > 1 ? "s" : ""} from the recorded policy`
                    : "Recorded policy"}
            </span>
          </header>
          {error && <Problem what="the plan" error={error} />}
          {spec && (
            <Stage
              className="flow-stage"
              build={flowScene(spec, flow)}
              deps={[specKey]}
            >
              <ul className="flow-labels" aria-hidden="true">
                {spec.nodes.map((n) => (
                  <li
                    key={n.id}
                    style={{
                      left: `${n.x * 100}%`,
                      top: `calc(${n.y * 100}% + ${n.r + 10}px)`,
                    }}
                  >
                    {n.id === "payment"
                      ? `${values.amount} USDC owed`
                      : n.id === "payee"
                        ? "Recipient"
                        : n.id}
                  </li>
                ))}
              </ul>
            </Stage>
          )}
          {plan && (
            <>
              <table className="ledger ledger-wide">
                <caption>How the engine would fund it</caption>
                <thead>
                  <tr>
                    <th scope="col">Source</th>
                    <th scope="col" className="num">
                      Sold or used
                    </th>
                    <th scope="col" className="num">
                      Guaranteed USDC
                    </th>
                    <th scope="col">Route</th>
                  </tr>
                </thead>
                <tbody>
                  {plan.legs.map((l, i) => {
                    const q = quotes.find(
                      (x) => x.evidence.id === l.quote_evidence_id,
                    );
                    return (
                      <tr key={i}>
                        <th scope="row">
                          <span
                            className="swatch"
                            style={{
                              background: SYMBOL_COLOR[l.source.asset.symbol],
                            }}
                            aria-hidden="true"
                          />
                          {l.action === "use_existing"
                            ? `${l.source.asset.symbol} on hand`
                            : `Swap ${l.source.asset.symbol}`}
                        </th>
                        <td className="num">
                          {amount(l.source.raw, l.source.asset.decimals, 6)}
                        </td>
                        <td className="num">
                          {amount(
                            l.min_output.raw,
                            l.min_output.asset.decimals,
                            6,
                          )}
                        </td>
                        <td>
                          {q ? (
                            <>
                              {q.quote.route
                                .map((r) => r.swap.label)
                                .join(", ")}
                              , impact{" "}
                              {percentOfFraction(
                                roundDecimal(q.quote.price_impact, 6),
                              )}
                            </>
                          ) : (
                            "No conversion"
                          )}
                        </td>
                      </tr>
                    );
                  })}
                  {plan.legs.length === 0 && (
                    <tr>
                      <td colSpan={4}>
                        No admissible source under this policy.
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
              {plan.shortfalls.length > 0 && (
                <p className="shortfall">
                  Short by{" "}
                  {plan.shortfalls
                    .map(
                      (s) =>
                        `${amount(s.raw, s.asset.decimals)} ${s.asset.symbol}`,
                    )
                    .join(", ")}
                  .
                </p>
              )}
              <Gates
                capture={capture}
                plan={plan}
                quotes={quotes}
                values={values}
              />
              {failures.length > 0 && (
                <details className="findings">
                  <summary>
                    {failures.length} constraint{failures.length > 1 ? "s" : ""}{" "}
                    rejected candidate routes
                  </summary>
                  <ul>
                    {failures.map(([rule, details]) => (
                      <li key={rule}>
                        <strong>{RULES[rule] ?? rule}</strong>
                        {details.length > 1
                          ? `, ${details.length} combinations`
                          : `: ${details[0]}`}
                      </li>
                    ))}
                  </ul>
                </details>
              )}
              <p className="plan-foot">
                {plan.assumptions.join(" ")}{" "}
                {evidence && (
                  <Cite
                    title="Evidence behind this plan"
                    items={evidence.items}
                  >
                    Inspect {evidence.items.length} sources
                  </Cite>
                )}
              </p>
            </>
          )}
        </section>
      </div>
    </div>
  );
}

const RULES: Record<string, string> = {
  market_capacity: "CoinGecko volume or pool capacity",
  source_share: "Share of holding sold",
  route_overlap: "Routes share liquidity and cannot be summed",
  coverage: "Coverage",
  price_impact: "Price impact",
  market_deviation: "Price sources disagree",
};

function Gates({
  capture,
  plan,
  quotes,
  values,
}: {
  capture: FundingCapture;
  plan: FundingPlan;
  quotes: Quote[];
  values: Values;
}) {
  return (
    <section className="gates" aria-labelledby="gates-title">
      <h3 id="gates-title">CoinGecko capacity gates</h3>
      <p className="gates-lede">
        Before any route is considered, CoinGecko's on-chain 24h volume and pool
        reserves set a ceiling on how much of each asset can be sold without
        moving the market. Jupiter only decides how, never how much.
      </p>
      <ul className="gate-list">
        {capture.markets
          .filter((m) => m.asset.symbol !== "USDC")
          .map((m) => {
            const q = quotes.find(
              (x) => x.quote.input.asset.symbol === m.asset.symbol,
            );
            const ceil = q ? ceilingOf(plan, q.evidence.id) : null;
            const used = plan.legs.find(
              (l) => l.source.asset.symbol === m.asset.symbol,
            );
            const valuation = plan.findings.find(
              (f) =>
                f.rule === "swap_valuation" &&
                used &&
                f.detail.startsWith(String(used.source.raw)),
            );
            const engineCeil = valuation
              ? /ceiling USD ([0-9.]+)/.exec(valuation.detail)?.[1]
              : null;
            return (
              <li
                key={m.asset.symbol}
                className={`gate ${ceil ? "gate-closed" : used ? "gate-open" : ""}`}
              >
                <p className="gate-asset">
                  <span
                    className="swatch"
                    style={{ background: SYMBOL_COLOR[m.asset.symbol] }}
                    aria-hidden="true"
                  />
                  {m.asset.symbol}
                </p>
                <dl>
                  <div>
                    <dt>24h on-chain volume</dt>
                    <dd className="num">
                      {m.current.onchain_volume_24h_usd
                        ? usd(m.current.onchain_volume_24h_usd, 0)
                        : "unreported"}
                    </dd>
                  </div>
                  <div>
                    <dt>Pool reserves</dt>
                    <dd className="num">
                      {m.pool_reserve_usd
                        ? usd(m.pool_reserve_usd, 0)
                        : "unreported"}
                    </dd>
                  </div>
                  <div>
                    <dt>7-day TWAP</dt>
                    <dd className="num">{usd(m.history.twap_7d_usd, 2)}</dd>
                  </div>
                  <div>
                    <dt>
                      Allowed at{" "}
                      {percentOfFraction(values.max_daily_volume_share!)} of
                      volume
                    </dt>
                    <dd className="num">
                      {ceil ? (
                        <span className="neg">{usd(ceil, 2)}, too small</span>
                      ) : engineCeil ? (
                        usd(engineCeil, 2)
                      ) : (
                        <span className="muted">not needed</span>
                      )}
                    </dd>
                  </div>
                </dl>
              </li>
            );
          })}
      </ul>
      <CoinGeckoCredit compact />
    </section>
  );
}
