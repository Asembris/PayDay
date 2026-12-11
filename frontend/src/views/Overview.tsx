import { useMemo, useRef, useState } from "react";
import { api, JITO_TREASURY } from "../api/client";
import type {
  CaseAudit,
  CaseSummary,
  FundingPlan,
  Inventory,
  SpotMarket,
  TreasurySnapshot,
} from "../api/types";
import { Cite } from "../components/Evidence";
import { ProvenanceKey, Stamp } from "../components/Provenance";
import { CoinGeckoCredit, Mark } from "../components/Shell";
import { Stage } from "../components/Stage";
import { Loading, Problem, Verdict } from "../components/ui";
import {
  amount,
  date,
  dateTime,
  magnitude,
  short,
  slot,
  usd,
} from "../lib/format";
import { href } from "../lib/router";
import { useAsync } from "../lib/useAsync";
import { rosetteScene, type RosetteBand } from "../three/rosetteScene";
import { FEATURED } from "../lib/catalog";

const BAND_COLORS: Record<string, string> = {
  JTO: "#2e6b5b",
  JitoSOL: "#a8863a",
  SOL: "#1a2a33",
  USDC: "#2a6a86",
};
const SYMBOLS = ["JTO", "JitoSOL", "SOL", "USDC"];
const COMPLETENESS: Record<string, string> = {
  complete: "Every holding is included.",
  filtered: "Supported assets only.",
  partial:
    "Supported assets only; other tokens the treasury holds are excluded.",
};

interface TreasuryView {
  provenance: "live" | "recorded";
  snapshot: TreasurySnapshot;
  totals: { symbol: string; raw: string | number; decimals: number }[];
  prices: Record<string, SpotMarket | null>;
  evidence: Inventory["evidence"];
  note?: string;
}

async function loadTreasury(): Promise<TreasuryView> {
  try {
    const inv = await api.liveTreasury(JITO_TREASURY);
    const prices = Object.fromEntries(
      await Promise.all(
        SYMBOLS.map(
          async (s) => [s, await api.liveMarket(s).catch(() => null)] as const,
        ),
      ),
    );
    return {
      provenance: "live",
      snapshot: inv.snapshot,
      totals: inv.totals.map((t) => ({
        symbol: t.asset.symbol,
        raw: t.raw,
        decimals: t.asset.decimals,
      })),
      prices,
      evidence: [
        ...inv.evidence,
        ...Object.values(prices).flatMap((p) => p?.evidence ?? []),
      ],
    };
  } catch (e) {
    // Live reads need the backend's provider keys. Fall back to the committed December 11 capture.
    const cap = await api.fundingCapture();
    const sums = new Map<string, { raw: bigint; decimals: number }>();
    for (const h of cap.inputs.treasury.holdings) {
      const s = sums.get(h.amount.asset.symbol) ?? {
        raw: 0n,
        decimals: h.amount.asset.decimals,
      };
      s.raw += BigInt(h.amount.raw);
      sums.set(h.amount.asset.symbol, s);
    }
    return {
      provenance: "recorded",
      snapshot: cap.inputs.treasury,
      totals: [...sums].map(([symbol, v]) => ({
        symbol,
        raw: v.raw.toString(),
        decimals: v.decimals,
      })),
      prices: Object.fromEntries(
        cap.markets.map((m) => [m.asset.symbol, m.current]),
      ),
      evidence: [
        ...cap.inputs.evidence,
        ...cap.markets.flatMap((m) => m.current.evidence),
      ],
      note: e instanceof Error ? e.message : String(e),
    };
  }
}

function aggregate(p: SpotMarket | null | undefined) {
  return p?.prices.find((x) => x.source === "coingecko") ?? null;
}

export function TreasurySeal() {
  const state = useAsync(loadTreasury, []);
  const pointer = useRef({ x: 0, y: 0 }).current;
  const bands = useMemo<RosetteBand[]>(() => {
    if (state.status !== "ready")
      return SYMBOLS.map((s) => ({
        key: s,
        weight: 0.25,
        color: BAND_COLORS[s]!,
      }));
    const { totals, prices } = state.data;
    const values = SYMBOLS.map((s) => {
      const t = totals.find((x) => x.symbol === s);
      const p = aggregate(prices[s]);
      return t && p
        ? (magnitude(String(t.raw)) / 10 ** t.decimals) * magnitude(p.usd_price)
        : 0;
    });
    const sum = values.reduce((a, b) => a + b, 0) || 1;
    return SYMBOLS.map((s, i) => ({
      key: s,
      weight: values[i]! / sum,
      color: BAND_COLORS[s]!,
    }));
  }, [state]);

  return (
    <section className="seal" aria-labelledby="seal-title">
      <Stage
        className="seal-stage"
        build={rosetteScene(bands, pointer)}
        deps={[bands.map((b) => b.weight.toFixed(4)).join()]}
        onPointerMove={(e) => {
          const r = e.currentTarget.getBoundingClientRect();
          pointer.x = (e.clientX - r.left) / r.width - 0.5;
          pointer.y = (e.clientY - r.top) / r.height - 0.5;
        }}
        onPointerLeave={() => {
          pointer.x = 0;
          pointer.y = 0;
        }}
      />
      <div className="seal-ledger">
        <h2 id="seal-title" className="seal-title">
          Jito DAO treasury
          {state.status === "ready" && <Stamp kind={state.data.provenance} />}
        </h2>
        {state.status === "loading" && <Loading what="the treasury" />}
        {state.status === "error" && (
          <Problem what="the treasury" error={state.error} />
        )}
        {state.status === "ready" && (
          <>
            <p className="seal-meta">
              <a
                href={`https://solscan.io/account/${state.data.snapshot.owner}`}
                target="_blank"
                rel="noreferrer"
                className="code"
              >
                {short(state.data.snapshot.owner, 6, 6)}
              </a>
              {state.data.snapshot.slot != null
                ? `, ${slot(state.data.snapshot.slot)}`
                : ""}
              , read {dateTime(state.data.snapshot.as_of)}.{" "}
              {COMPLETENESS[state.data.snapshot.completeness]}
            </p>
            <table className="ledger">
              <caption className="visually-hidden">
                Treasury holdings and CoinGecko prices
              </caption>
              <thead>
                <tr>
                  <th scope="col">Asset</th>
                  <th scope="col" className="num">
                    Held
                  </th>
                  <th scope="col" className="num">
                    CoinGecko
                  </th>
                </tr>
              </thead>
              <tbody>
                {SYMBOLS.map((s) => {
                  const t = state.data.totals.find((x) => x.symbol === s);
                  const p = aggregate(state.data.prices[s]);
                  return (
                    <tr key={s}>
                      <th scope="row">
                        <span
                          className="swatch"
                          style={{ background: BAND_COLORS[s] }}
                          aria-hidden="true"
                        />
                        {s}
                      </th>
                      <td className="num">
                        {t ? amount(t.raw, t.decimals, 2) : "not held"}
                      </td>
                      <td className="num">
                        {p
                          ? usd(
                              p.usd_price,
                              p.usd_price.startsWith("0.") ? 4 : 2,
                            )
                          : "unavailable"}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
            <p className="seal-caption">
              Each band of the seal is one holding. Its relief scales with the
              holding's share of value at CoinGecko's aggregate price, so the
              engraving changes when the treasury does.
            </p>
            <p className="seal-foot">
              <Cite
                title="Treasury and market evidence"
                items={state.data.evidence}
              >
                Inspect {state.data.evidence.length} sources
              </Cite>
              <CoinGeckoCredit compact />
            </p>
            {state.data.note && (
              <p className="seal-note">
                Live reads unavailable, showing the December 11 capture instead.
              </p>
            )}
          </>
        )}
      </div>
    </section>
  );
}

function Docket() {
  const state = useAsync(async () => {
    const [cases, catalog] = await Promise.all([
      api.cases(),
      api.recordedCatalog().catch(() => [] as string[]),
    ]);
    const details = await Promise.all(
      cases.map(async (c) => {
        const [audit, plan] = await Promise.all([
          api.audit(c.id).catch(() => null),
          api.caseFunding(c.id).catch(() => null),
        ]);
        return { c, audit, plan };
      }),
    );
    return { details, catalog };
  }, []);
  if (state.status === "loading") return <Loading what="governance cases" />;
  if (state.status === "error")
    return <Problem what="governance cases" error={state.error} />;
  const order = ["jip5", "jip8", "jip20", "jip41"];
  const rows = [...state.data.details].sort(
    (a, b) =>
      order.findIndex((p) => a.c.id.startsWith(p)) -
      order.findIndex((p) => b.c.id.startsWith(p)),
  );
  return (
    <ol className="docket">
      {rows.map(({ c, audit, plan }) => (
        <DocketRow
          key={c.id}
          c={c}
          audit={audit}
          plan={plan}
          catalog={state.data.catalog}
        />
      ))}
    </ol>
  );
}

function DocketRow({
  c,
  audit,
  plan,
  catalog,
}: {
  c: CaseSummary;
  audit: CaseAudit | null;
  plan: FundingPlan | null;
  catalog: string[];
}) {
  const prefix = c.id.split("-")[0]!;
  const record = catalog.find((id) => id.startsWith(prefix + "-"));
  const issues = audit?.issues.length;
  const [jip, ...rest] = c.title.split(":");
  return (
    <li className="docket-row">
      <a className="docket-link" href={href({ view: "case", id: c.id })}>
        <span className="docket-jip">{jip}</span>
        <span className="docket-title">
          {rest
            .join(":")
            .replace(/\s*\((historical replay|live, proposed)\)/, "")
            .trim()}
        </span>
      </a>
      <span className="docket-stamp">
        <Stamp kind={c.mode === "replay" ? "historical" : "live"} />
      </span>
      <span className="docket-date">As of {date(c.as_of)}</span>
      <span className="docket-audit">
        {issues === undefined
          ? "Audit unavailable"
          : issues === 0
            ? "no blocking issues"
            : `${issues} blocking issues`}
      </span>
      <span className="docket-verdict">
        {plan ? <Verdict value={plan.readiness} /> : "—"}
      </span>
      {record && (
        <a
          className="docket-run"
          href={href({ view: "investigations", id: record })}
        >
          Replay the verified investigation
        </a>
      )}
    </li>
  );
}

export function Overview() {
  const [showKey, setShowKey] = useState(false);
  return (
    <div className="view overview">
      <section className="hero" aria-labelledby="hero-title">
        <div className="hero-copy">
          <h1 id="hero-title" className="display">
            Before a treasury pays, Payday proves it can.
          </h1>
          <p className="lede">
            An autonomous agent for Solana DAO treasuries. It reads governance
            and balances, prices them with CoinGecko, finds executable Jupiter
            routes, simulates the unsigned payment and has an independent model
            check every claim against the evidence. It never holds a key.
          </p>
          <div className="hero-actions">
            <a
              className="btn btn-primary"
              href={href({ view: "investigations", id: FEATURED })}
            >
              Watch an agent recover from a failed route
            </a>
            <a className="btn" href={href({ view: "funding" })}>
              Change the policy and replay funding
            </a>
          </div>
          <button
            type="button"
            className="key-toggle"
            aria-expanded={showKey}
            aria-controls="prov-key"
            onClick={() => setShowKey((v) => !v)}
          >
            <Mark size={18} />
            <span className="key-toggle-text">
              <span data-show={!showKey || undefined}>
                How to read the provenance stamps
              </span>
              <span data-show={showKey || undefined}>
                Hide the provenance stamps
              </span>
            </span>
          </button>
          <div
            id="prov-key"
            className="prov-reveal"
            data-open={showKey || undefined}
            inert={!showKey || undefined}
          >
            <div className="prov-reveal-inner">
              <ProvenanceKey />
            </div>
          </div>
        </div>
        <TreasurySeal />
      </section>

      <section className="section" aria-labelledby="docket-title">
        <header className="section-head">
          <h2 id="docket-title">The governance docket</h2>
          <p className="section-lede">
            Four Jito proposals, each assessed only with what was knowable at
            its cutoff. What happened afterwards is held out and shown beside
            the verdict.
          </p>
        </header>
        <Docket />
      </section>
    </div>
  );
}
