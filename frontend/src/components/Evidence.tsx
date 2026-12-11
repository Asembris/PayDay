import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from "react";
import type { Evidence } from "../api/types";
import { dateTime, slot as fmtSlot, solscanAccount, solscanTx } from "../lib/format";

interface Sheet {
  title: string;
  intro?: string;
  items: Evidence[];
  missing?: string[];
}

const Ctx = createContext<(sheet: Sheet) => void>(() => undefined);

export const useEvidence = () => useContext(Ctx);

const SOURCE: Record<string, string> = {
  onchain_account: "Solana account",
  onchain_transaction: "Solana transaction",
  onchain_proposal: "Governance account",
  governance_forum: "Governance forum",
  market_api: "Market data",
  liquidity_api: "Jupiter route",
  simulation_rpc: "Simulation receipt",
  derived: "Derived objective",
  rpc: "RPC read",
};

function provider(e: Evidence): string {
  const d = e.description.toLowerCase();
  if (d.includes("coingecko")) return "CoinGecko";
  if (d.includes("jupiter") || e.source_type === "liquidity_api") return "Jupiter";
  if (e.source_type.startsWith("onchain") || e.source_type === "simulation_rpc") return "Helius RPC";
  if (e.source_type === "governance_forum") return "Jito forum";
  return SOURCE[e.source_type] ?? e.source_type;
}

function locatorLink(e: Evidence): { href: string; label: string } | null {
  const loc = e.locator ?? "";
  if (/^[1-9A-HJ-NP-Za-km-z]{80,90}$/.test(loc)) return { href: solscanTx(loc), label: "Open transaction on Solscan" };
  if (/^[1-9A-HJ-NP-Za-km-z]{32,44}$/.test(loc)) return { href: solscanAccount(loc), label: "Open account on Solscan" };
  return null;
}

function coingeckoPage(e: Evidence): string | null {
  const m = /\/coins\/([a-z0-9-]+)\//.exec(e.locator ?? "") ?? /ids=([a-z0-9-]+)/.exec(e.locator ?? "");
  return m ? `https://www.coingecko.com/en/coins/${m[1]}` : null;
}

export function EvidenceProvider({ children }: { children: ReactNode }) {
  const [sheet, setSheet] = useState<Sheet | null>(null);
  const dialog = useRef<HTMLDialogElement>(null);
  const opener = useRef<Element | null>(null);

  const open = useCallback((next: Sheet) => {
    opener.current = document.activeElement;
    setSheet(next);
  }, []);

  useEffect(() => {
    const d = dialog.current;
    if (!d) return;
    if (sheet && !d.open) {
      if (typeof d.showModal === "function") d.showModal();
      else d.setAttribute("open", "");
    }
  }, [sheet]);

  const close = () => {
    const d = dialog.current;
    if (d?.open) {
      if (typeof d.close === "function") d.close();
      else d.removeAttribute("open");
    }
    setSheet(null);
    (opener.current as HTMLElement | null)?.focus?.();
  };

  return (
    <Ctx.Provider value={open}>
      {children}
      <dialog
        ref={dialog}
        className="drawer"
        aria-labelledby="drawer-title"
        onClose={() => setSheet(null)}
        onCancel={(e) => {
          e.preventDefault();
          close();
        }}
        onClick={(e) => e.target === dialog.current && close()}
      >
        {sheet && (
          <div className="drawer-body">
            <header className="drawer-head">
              <h2 id="drawer-title">{sheet.title}</h2>
              <button type="button" className="btn btn-quiet" onClick={close}>
                Close
              </button>
            </header>
            {sheet.intro && <p className="drawer-intro">{sheet.intro}</p>}
            <ol className="evidence-list">
              {sheet.items.map((e) => {
                const link = locatorLink(e);
                const gecko = provider(e) === "CoinGecko" ? coingeckoPage(e) : null;
                return (
                  <li key={e.id} className="evidence-item" data-provider={provider(e)}>
                    <p className="evidence-kind">
                      <span>{provider(e)}</span>
                      <span className="evidence-type">{SOURCE[e.source_type] ?? e.source_type}</span>
                    </p>
                    <p className="evidence-desc">{e.description}</p>
                    <dl className="evidence-meta">
                      <div>
                        <dt>Observed</dt>
                        <dd>{dateTime(e.observed_at)}</dd>
                      </div>
                      {e.slot != null && (
                        <div>
                          <dt>Slot</dt>
                          <dd className="num">{fmtSlot(e.slot).replace("slot ", "")}</dd>
                        </div>
                      )}
                      {e.locator && (
                        <div className="wide">
                          <dt>{e.locator.startsWith("/") ? "Request" : "Locator"}</dt>
                          <dd className="code">{e.locator}</dd>
                        </div>
                      )}
                      {e.content_sha256 && (
                        <div className="wide">
                          <dt>SHA-256</dt>
                          <dd className="code">{e.content_sha256}</dd>
                        </div>
                      )}
                      <div className="wide">
                        <dt>Evidence ID</dt>
                        <dd className="code">{e.id}</dd>
                      </div>
                    </dl>
                    <p className="evidence-links">
                      {e.url && (
                        <a href={e.url} target="_blank" rel="noreferrer">
                          Open source
                        </a>
                      )}
                      {link && (
                        <a href={link.href} target="_blank" rel="noreferrer">
                          {link.label}
                        </a>
                      )}
                      {gecko && (
                        <a href={gecko} target="_blank" rel="noreferrer">
                          View on CoinGecko
                        </a>
                      )}
                    </p>
                  </li>
                );
              })}
            </ol>
            {sheet.missing && sheet.missing.length > 0 && (
              <p className="drawer-note">
                {sheet.missing.length} cited record{sheet.missing.length > 1 ? "s are" : " is"} held in the run's
                verification exhibits rather than its evidence list: {sheet.missing.join(", ")}.
              </p>
            )}
          </div>
        )}
      </dialog>
    </Ctx.Provider>
  );
}

/** A button that opens the cited evidence. Renders nothing when there is nothing to cite. */
export function Cite({
  title,
  items,
  intro,
  missing,
  children,
}: {
  title: string;
  items: Evidence[];
  intro?: string;
  missing?: string[];
  children?: ReactNode;
}) {
  const open = useEvidence();
  if (!items.length && !missing?.length) return null;
  return (
    <button type="button" className="cite" onClick={() => open({ title, items, intro, missing })}>
      {children ?? `${items.length} source${items.length === 1 ? "" : "s"}`}
    </button>
  );
}

export function pick(all: Evidence[], ids: readonly string[]): { items: Evidence[]; missing: string[] } {
  const map = new Map(all.map((e) => [e.id, e]));
  const items: Evidence[] = [];
  const missing: string[] = [];
  for (const id of new Set(ids)) {
    const e = map.get(id);
    if (e) items.push(e);
    else missing.push(id);
  }
  return { items, missing };
}
