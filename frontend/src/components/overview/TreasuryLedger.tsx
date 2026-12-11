import { useEffect, useState, type CSSProperties } from "react";
import { amount, dateTime, short, slot, usd, usdCompact } from "../../lib/format";
import { hasValuation, HOLDING_COLORS, sharePercent, totalLabel, type TreasuryState } from "../../lib/treasury";
import { Cite } from "../Evidence";
import { Stamp } from "../Provenance";
import { CoinGeckoCredit } from "../Shell";
import { Loading, Problem } from "../ui";
import "../../styles/treasury.css";

const COMPLETENESS: Record<string, string> = {
  complete: "Every holding is included.",
  filtered: "Supported assets only.",
  partial: "Supported assets only; other tokens the treasury holds are excluded.",
};

/** Seconds-precise age of a reading, refreshed every second while shown. */
function useAge(iso: string | undefined): string | null {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const t = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(t);
  }, []);
  if (!iso) return null;
  const s = Math.max(0, Math.round((now - new Date(iso).getTime()) / 1000));
  if (s < 60) return `${s} s ago`;
  if (s < 3600) return `${Math.floor(s / 60)} min ago`;
  if (s < 86400) return `${Math.floor(s / 3600)} h ago`;
  return `${Math.floor(s / 86400)} days ago`;
}

/**
 * The treasury, as a ledger that is wired to the seal: hovering or focusing a row lights that
 * holding's band and collar arc, and the seal reports back the row under the pointer.
 */
export function TreasuryLedger({
  state,
  focus,
  onFocus,
}: {
  state: TreasuryState;
  focus: string | null;
  onFocus: (key: string | null) => void;
}) {
  const view = state.view;
  const age = useAge(view?.snapshot.as_of);
  const max = Math.max(1, ...(view?.holdings.map((h) => h.shareBps) ?? [1]));

  return (
    <section className="treasury" aria-labelledby="treasury-title" data-provenance={view?.provenance}>
      <header className="treasury-head">
        <h2 id="treasury-title" className="treasury-title">
          Jito DAO treasury
          {view && <Stamp kind={view.provenance} />}
        </h2>
        {view && (
          <>
            <p className="treasury-total">
              <span className="treasury-total-figure">{hasValuation(view) ? usd(view.total) : "Unpriced"}</span>
              <span className="treasury-total-label">
                {hasValuation(view) ? usdCompact(view.total) + "," : ""} {totalLabel(view)}
              </span>
            </p>
            <p className="treasury-meta">
              <a
                href={`https://solscan.io/account/${view.snapshot.owner}`}
                target="_blank"
                rel="noreferrer"
                className="code"
              >
                {short(view.snapshot.owner, 6, 6)}
              </a>
              {view.snapshot.slot != null ? `, ${slot(view.snapshot.slot)}` : ""}, read {dateTime(view.snapshot.as_of)}
              {view.provenance === "live" && age ? <span className="treasury-age"> ({age})</span> : null}.{" "}
              {COMPLETENESS[view.snapshot.completeness]}
            </p>
          </>
        )}
      </header>

      <div className="treasury-body">
        {!view && !state.error && <Loading what="the treasury" />}
        {!view && state.error && <Problem what="the treasury" error={state.error} />}
        {view && (
          <table className="holdings" onMouseLeave={() => onFocus(null)}>
            <caption className="visually-hidden">
              Treasury holdings, CoinGecko aggregate prices and indicative values. Hover or focus a row to light its band in
              the seal.
            </caption>
            <thead>
              <tr>
                <th scope="col">Asset</th>
                <th scope="col" className="num">
                  Held
                </th>
                <th scope="col" className="num">
                  CoinGecko price
                </th>
                <th scope="col" className="num">
                  Indicative value
                </th>
                <th scope="col">Share of value</th>
              </tr>
            </thead>
            <tbody>
              {view.holdings.map((h, i) => (
                <tr
                  key={`${view.provenance}-${h.symbol}`}
                  tabIndex={0}
                  data-focus={focus === h.symbol || undefined}
                  data-dim={(focus && focus !== h.symbol) || undefined}
                  onMouseEnter={() => onFocus(h.symbol)}
                  onFocus={() => onFocus(h.symbol)}
                  onBlur={() => onFocus(null)}
                  style={{ "--hue": HOLDING_COLORS[h.symbol], "--i": i } as CSSProperties}
                >
                  <th scope="row">
                    <span className="holding-key">
                      <span className="swatch" style={{ background: HOLDING_COLORS[h.symbol] }} aria-hidden="true" />
                      {h.symbol}
                    </span>
                  </th>
                  <td className="num">{h.raw !== "0" ? amount(h.raw, h.decimals, 2) : "not held"}</td>
                  <td className="num">{h.price ? usd(h.price, h.price.startsWith("0.") ? 4 : 2) : "unavailable"}
                    {h.priceAsOf && <time className="row-label" dateTime={h.priceAsOf}>{dateTime(h.priceAsOf)}</time>}
                  </td>
                  <td className="num">{h.value ? usd(h.value) : "not valued"}</td>
                  <td className="holding-share">
                    <span className="share-bar" aria-hidden="true">
                      <span style={{ transform: `scaleX(${h.shareBps / max})` }} />
                    </span>
                    <span className="share-figure">{h.value === null ? "—" : sharePercent(h.shareBps)}</span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
        {view && (
          <footer className="treasury-foot">
            <p>
              Each band of the seal is one holding; its relief, and its arc on the graduated collar, scale with the holding's
              share of indicative value. Value is quantity times CoinGecko's aggregate price, computed exactly. Before any
              sale, Payday also checks CoinGecko volume, pool reserves and the seven-day TWAP.
            </p>
            <div className="treasury-foot-row">
              <Cite title="Treasury and market evidence" items={view.evidence}>
                Inspect {view.evidence.length} sources
              </Cite>
              <CoinGeckoCredit compact />
            </div>
            {view.provenance === "recorded" && state.liveError && (
              <p className="treasury-note">Showing the December 11 capture. {state.liveError.includes("401") ? <a href="#/investigations">Enable judge access for current reads.</a> : "The provider read was unavailable."}</p>
            )}
          </footer>
        )}
      </div>
    </section>
  );
}
