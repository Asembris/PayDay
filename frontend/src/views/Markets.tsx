import { useMemo } from "react";
import { hasInvitation } from "../api/live";
import { api } from "../api/client";
import type { FundingMarket, SpotMarket } from "../api/types";
import { Cite } from "../components/Evidence";
import { Stamp } from "../components/Provenance";
import { CoinGeckoCredit } from "../components/Shell";
import { Loading, Problem } from "../components/ui";
import { COINGECKO_IDS } from "../lib/assets";
import { bps, dateTime, magnitude, usd } from "../lib/format";
import { useAsync } from "../lib/useAsync";
import { ViewHead } from "../components/Engraving";

const SYMBOLS = ["SOL", "JitoSOL", "JTO", "USDC"] as const;

const SOURCE_LABEL: Record<string, string> = {
  coingecko: "CoinGecko aggregate",
  coingecko_onchain: "CoinGecko on-chain",
  jupiter: "Jupiter price",
};

const places = (p: string) => (p.startsWith("0.") ? 4 : 2);

export default function Markets() {
  return (
    <div className="view markets">
      <ViewHead title="What CoinGecko contributes" lobes={9}>
        <p className="lede">
          Jupiter can tell Payday how to sell an asset. CoinGecko tells it how
          much it can sell, and whether a price is believable. Every funding
          decision is checked against CoinGecko's aggregate price, its on-chain
          DEX price, 24h volume, pool reserves and a seven-day hourly history.
        </p>
        <CoinGeckoCredit />
      </ViewHead>
      <ol className="contribution">
        <li>
          <h2>Valuation</h2>
          <p>
            Aggregate USD prices value every holding and obligation. Sells are
            costed at the higher of spot and seven-day TWAP.
          </p>
        </li>
        <li>
          <h2>Agreement</h2>
          <p>
            Aggregate, on-chain and Jupiter prices must agree within policy, or
            the route is refused as unreliable.
          </p>
        </li>
        <li>
          <h2>Capacity</h2>
          <p>
            On-chain 24h volume and pool reserves cap the size of any conversion
            before a route is quoted.
          </p>
        </li>
        <li>
          <h2>History</h2>
          <p>
            An hourly market-chart archive gives the TWAP and the context a
            reviewer needs to judge today's price.
          </p>
        </li>
      </ol>
      <LiveBoard />
      <History />
    </div>
  );
}

async function recordedMarkets() {
  const [cap, multi] = await Promise.all([
    api.fundingCapture(),
    api.multiswap(),
  ]);
  const bySymbol = new Map<string, FundingMarket>();
  for (const m of [...multi.funding.markets, ...cap.markets])
    bySymbol.set(m.asset.symbol, m);
  return SYMBOLS.map((s) => bySymbol.get(s)).filter(
    (m): m is FundingMarket => !!m,
  );
}

function LiveBoard() {
  const state = useAsync(async () => {
    const live: [string, SpotMarket][] = [];
    if (hasInvitation()) {
      for (const symbol of SYMBOLS) {
        const market = await api.liveMarket(symbol).catch(() => null);
        if (market) live.push([symbol, market]);
      }
    }
    if (live.length) return { live: true, markets: live };
    const recorded = await recordedMarkets();
    return { live: false, markets: recorded.map(m => [m.asset.symbol, m.current] as const) };
  }, []);
  if (state.status === "loading") return <Loading what="market observations" />;
  if (state.status === "error")
    return <Problem what="market observations" error={state.error} />;
  const { live, markets: all } = state.data;
  const missing = SYMBOLS.filter(s => !all.some(([symbol]) => s === symbol));
  return (
    <section className="section" aria-labelledby="live-title">
      <header className="section-head">
        <h2 id="live-title">
          Market observations <Stamp kind={live ? "live" : "recorded"} />
        </h2>
        <p className="section-lede">
          Disagreement is reported in basis points against the CoinGecko
          aggregate.
        </p>
      </header>
      {!live && <p className="muted">
        Recorded December 11, 2026. These observations come from two funding runs at different times.
        {" "}{hasInvitation() ? "Live quotes are unavailable." : "Live prices require enabled judge access."}
      </p>}
      {missing.length > 0 && <p>Unavailable in this reading: {missing.join(", ")}.</p>}
      <div className="quotes">
        {all.map(([s, m]) => (
          <article key={s} className="quote-card" aria-labelledby={`q-${s}`}>
            <header>
              <h3 id={`q-${s}`}>{s}</h3>
              <a
                href={`https://www.coingecko.com/en/coins/${COINGECKO_IDS[s]}`}
                target="_blank"
                rel="noreferrer"
              >
                {s} on CoinGecko
              </a>
            </header>
            <dl>
              {m.prices.map((p) => (
                <div key={p.source} data-source={p.source}>
                  <dt>{SOURCE_LABEL[p.source] ?? p.source}</dt>
                  <dd className="num">
                    {usd(p.usd_price, places(p.usd_price))} <small>{dateTime(p.observed_at)}</small>
                  </dd>
                </div>
              ))}
              <div>
                <dt>Jupiter against aggregate</dt>
                <dd className="num">{bps(m.jupiter_difference_bps)}</dd>
              </div>
              <div>
                <dt>On-chain 24h volume</dt>
                <dd className="num">
                  {m.onchain_volume_24h_usd
                    ? usd(m.onchain_volume_24h_usd, 0)
                    : "unreported"}
                </dd>
              </div>
            </dl>
            <footer>
              <span className="muted">
                {m.prices[0] ? dateTime(m.prices[0].observed_at) : ""}
              </span>
              <Cite title={`${s} market evidence`} items={m.evidence}>
                {m.evidence.length} sources
              </Cite>
            </footer>
          </article>
        ))}
      </div>
    </section>
  );
}

function History() {
  const state = useAsync(recordedMarkets, []);
  if (state.status === "loading") return <Loading what="market history" />;
  if (state.status === "error")
    return <Problem what="market history" error={state.error} />;
  return (
    <section className="section" aria-labelledby="hist-title">
      <header className="section-head">
        <h2 id="hist-title">
          Seven days, hour by hour <Stamp kind="recorded" />
        </h2>
        <p className="section-lede">
          The CoinGecko hourly archive frozen with the funding captures of 11
          December. The dashed line is the seven-day TWAP the engine uses as a
          valuation floor.
        </p>
      </header>
      <div className="ribbons">
        {state.data.map((m) => (
          <Ribbon key={m.asset.symbol} market={m} />
        ))}
      </div>
    </section>
  );
}

function Ribbon({ market }: { market: FundingMarket }) {
  const W = 560;
  const H = 120;
  const { path, area, twapY, lo, hi } = useMemo(() => {
    const pts = market.history.prices.map(
      (p) => [p.unix_ms, magnitude(p.usd)] as const,
    );
    const xs = pts.map((p) => p[0]);
    const ys = pts.map((p) => p[1]);
    const x0 = Math.min(...xs);
    const x1 = Math.max(...xs);
    const twap = magnitude(market.history.twap_7d_usd);
    let y0 = Math.min(...ys, twap);
    let y1 = Math.max(...ys, twap);
    if (y1 - y0 < y1 * 0.002) {
      y0 -= y1 * 0.001;
      y1 += y1 * 0.001;
    }
    const sx = (x: number) => ((x - x0) / (x1 - x0 || 1)) * W;
    const sy = (y: number) => H - 8 - ((y - y0) / (y1 - y0 || 1)) * (H - 16);
    const d = pts
      .map(
        ([x, y], i) =>
          `${i ? "L" : "M"}${sx(x).toFixed(1)},${sy(y).toFixed(1)}`,
      )
      .join("");
    const lowIdx = ys.indexOf(Math.min(...ys));
    const highIdx = ys.indexOf(Math.max(...ys));
    return {
      path: d,
      area: `${d}L${W},${H}L0,${H}Z`,
      twapY: sy(twap),
      lo: market.history.prices[lowIdx]!.usd,
      hi: market.history.prices[highIdx]!.usd,
    };
  }, [market]);
  const s = market.asset.symbol;
  return (
    <figure className="ribbon">
      <figcaption>
        <span className="ribbon-sym">{s}</span>
        <span className="num">
          TWAP{" "}
          {usd(market.history.twap_7d_usd, places(market.history.twap_7d_usd))},
          range {usd(lo, places(lo))} to {usd(hi, places(hi))}
        </span>
        <Cite title={`${s} hourly history`} items={[market.history.evidence]}>
          Source
        </Cite>
      </figcaption>
      <svg
        viewBox={`0 0 ${W} ${H}`}
        preserveAspectRatio="none"
        role="img"
        aria-label={`${s} hourly price over seven days`}
      >
        <path d={area} className="ribbon-area" />
        <path
          d={path}
          className="ribbon-line"
          vectorEffect="non-scaling-stroke"
        />
        <line
          x1={0}
          x2={W}
          y1={twapY}
          y2={twapY}
          className="ribbon-twap"
          vectorEffect="non-scaling-stroke"
        />
      </svg>
      <p className="ribbon-axis">
        <span>{market.history.prices.length} hourly points</span>
        <span>to {dateTime(market.history.as_of)}</span>
      </p>
    </figure>
  );
}
