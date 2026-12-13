import { useEffect, useMemo, useRef } from "react";
import { usdCompact } from "../../lib/format";
import { hasValuation, HOLDING_COLORS, sharePercent as percent, SYMBOLS, totalLabel, weightOf, type TreasuryState } from "../../lib/treasury";
import { rosetteScene, type RosetteBand, type SealController } from "../../three/rosetteScene";
import { Stamp } from "../Provenance";
import { Stage } from "../Stage";
import "../../styles/seal.css";

/**
 * The hero seal. The engraving is the treasury: one band per holding, a collar graduated in
 * percent, and the indicative value struck at the centre like a coin's denomination.
 */
export function TreasurySeal({
  state,
  focus,
  onFocus,
}: {
  state: TreasuryState;
  focus: string | null;
  onFocus: (key: string | null) => void;
}) {
  const pointer = useRef({ x: 0, y: 0 }).current;
  const control = useRef<SealController>({}).current;
  const view = state.view;

  const bands = useMemo<RosetteBand[]>(
    () =>
      (view?.holdings.map(h => h.symbol) ?? SYMBOLS).map((s) => {
        const h = view?.holdings.find((x) => x.symbol === s);
        return { key: s, weight: h ? weightOf(h) : 0.25, color: HOLDING_COLORS[s]! };
      }),
    [view],
  );
  const signature = bands.map((b) => b.weight.toFixed(4)).join();
  // Only the first engraving is cut line by line. When a live reading replaces the capture, the seal
  // is restruck already finished, with a brief flash, rather than vanishing and being redrawn.
  const firstSignature = useRef<string | null>(null);
  if (view && firstSignature.current === null) firstSignature.current = signature;
  const restruck = firstSignature.current !== null && firstSignature.current !== signature;
  // The stage mounts in a child effect, so its controller exists by the time this runs.
  useEffect(() => {
    control.setFocus?.(focus);
  }, [control, focus, signature]);

  const focused = focus ? view?.holdings.find((h) => h.symbol === focus) : null;

  return (
    <figure className="seal-figure" data-focus={focus || undefined}>
      <Stage
        className={`seal-stage${restruck ? " seal-restruck" : ""}`}
        key={restruck ? "restruck" : "first"}
        build={rosetteScene(bands, pointer, control)}
        deps={[signature]}
        options={restruck ? { startAt: 4 } : undefined}
        onPointerMove={(e) => {
          const r = e.currentTarget.getBoundingClientRect();
          const x = (e.clientX - r.left) / r.width;
          const y = (e.clientY - r.top) / r.height;
          pointer.x = x - 0.5;
          pointer.y = y - 0.5;
          if (e.pointerType === "mouse") {
            const key = control.pick?.(x, y) ?? null;
            if (key !== focus) onFocus(key);
          }
        }}
        onPointerLeave={() => {
          pointer.x = 0;
          pointer.y = 0;
          onFocus(null);
        }}
      >
        <div className="seal-center" aria-live="polite">
          {view ? (
            focused ? (
              <span className="seal-denom-wrap" key={`f-${focused.symbol}`}>
                <span className="seal-denom-key">
                  <span className="swatch" style={{ background: HOLDING_COLORS[focused.symbol] }} aria-hidden="true" />
                  {focused.symbol}
                </span>
                <span className="seal-denom seal-denom-s">{focused.value ? usdCompact(focused.value) : "unpriced"}</span>
                <span className="seal-denom-label">{focused.value === null ? "Share unavailable" : percent(focused.shareBps) + " of priced value"}</span>
              </span>
            ) : (
              <span className="seal-denom-wrap" key={`t-${view.provenance}-${view.total}`}>
                <span className="seal-denom">{hasValuation(view) ? usdCompact(view.total) : "Unpriced"}</span>
                <span className="seal-denom-label">{totalLabel(view)}</span>
              </span>
            )
          ) : (
            <span className="seal-denom-label">{state.error ? "Treasury unavailable" : "Engraving the treasury…"}</span>
          )}
        </div>
      </Stage>
      <figcaption className="seal-figcaption">
        {view && <Stamp kind={view.provenance} />}
        <span>
          {view?.provenance === "live"
            ? "Mainnet inventory read this session. Price coverage is shown below."
            : state.upgrading
              ? "December 11 capture shown while mainnet is read."
              : state.liveError ? "Live read unavailable. Showing the recorded treasury."
                : "Recorded on December 11, 2026. Current balances may differ."}
        </span>
        {state.upgrading && <span className="seal-reading" aria-hidden="true" />}
      </figcaption>
    </figure>
  );
}
