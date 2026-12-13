import "../styles/live-desk.css";
import { useEffect, useRef, useState } from "react";
import { JITO_TREASURY, api } from "../api/client";
import { setInvitation, streamInvestigation } from "../api/live";
import type { InvestigationResult, TraceEvent } from "../api/types";
import { useAsync } from "../lib/useAsync";
import { Stamp } from "./Provenance";

export function LiveInvestigation({ report }: { report: (result: InvestigationResult) => React.ReactNode }) {
  const access = useAsync(api.availability, []);
  const [kind, setKind] = useState<"treasury" | "proposal" | "payment">("treasury");
  const [address, setAddress] = useState(JITO_TREASURY);
  const [symbol, setSymbol] = useState<"USDC" | "SOL">("USDC");
  const [amount, setAmount] = useState("1.23");
  const [payee, setPayee] = useState("BuxGAw2bxBAWUynBQvjvSetB98nJtaY4yTDs3BSMXGGg");
  const code = useRef<HTMLInputElement>(null);
  const controller = useRef<AbortController | null>(null);
  const [busy, setBusy] = useState(false);
  const [events, setEvents] = useState<TraceEvent[]>([]);
  const [result, setResult] = useState<InvestigationResult>();
  const [message, setMessage] = useState("");
  useEffect(() => () => controller.current?.abort(), []);
  async function start(readOnly: boolean) {
    if (controller.current || access.status !== "ready" || !access.data.reads || (!readOnly && !access.data.investigations)) return;
    const active = new AbortController();
    controller.current = active;
    setBusy(true); setMessage(""); setResult(undefined); setEvents([]);
    try {
      if (code.current?.value) { setInvitation(code.current.value); code.current.value = ""; }
      if (readOnly) {
        await api.liveTreasury(JITO_TREASURY, true);
        setMessage("Treasury access enabled for this tab. Open Overview or Markets for current observations.");
      } else {
        const target = kind === "payment" ? {
          payment: { treasury: address.trim(), payee: payee.trim(), amount, symbol,
            deadline: new Date(Date.now() + 86_400_000).toISOString(), hypothetical: true as const },
        } : kind === "treasury" ? { treasury: address.trim() } : { proposal: address.trim() };
        const final = await streamInvestigation(target, active.signal, e => setEvents(previous => [...previous, e]));
        if (!active.signal.aborted) setResult(final);
      }
    } catch (error) {
      if (!active.signal.aborted) setMessage(error instanceof Error ? error.message : "Live request failed.");
    } finally {
      controller.current = null;
      if (!active.signal.aborted) setBusy(false);
    }
  }
  if (access.status === "loading") return <p className="live-desk">Checking live availability…</p>;
  if (access.status !== "ready" || !access.data.reads) {
    return <p className="live-desk"><Stamp kind="recorded" /> Live reads and new investigations are unavailable here. Replay any run below.</p>;
  }
  const readsOnly = !access.data.investigations;
  return <details className="live-desk">
    <summary>Open the live investigation desk</summary>
    <form onSubmit={e => { e.preventDefault(); void start(readsOnly); }}>
      <label>Judge invitation <input type="password" autoComplete="off" ref={code} placeholder="Invitation for this tab" /></label>
      <button type="button" disabled={busy} onClick={() => void start(true)}>Enable provider reads</button>
      {readsOnly ? <p>New investigations are unavailable. You can still replay every recording.</p> : <>
      <label>Investigate <select aria-label="Investigation target" value={kind} onChange={e => setKind(e.target.value as typeof kind)}>
        <option value="treasury">Treasury address</option><option value="proposal">Governance proposal</option><option value="payment">Hypothetical payment</option>
      </select></label>
      <label>Solana address <input required value={address} pattern="[1-9A-HJ-NP-Za-km-z]{32,44}" onChange={e => setAddress(e.target.value)} /></label>
      {kind === "payment" && <>
        <label>Settlement asset <select aria-label="Settlement asset" value={symbol} onChange={e => setSymbol(e.target.value as typeof symbol)}>
          <option>USDC</option><option>SOL</option>
        </select></label>
        <label>Hypothetical amount in {symbol} · due in 24 hours
          <input required inputMode="decimal" pattern={symbol === "SOL" ? "[0-9]+([.][0-9]{1,9})?" : "[0-9]+([.][0-9]{1,6})?"} value={amount} onChange={e => setAmount(e.target.value)} />
        </label>
        <label>Hypothetical recipient <input required pattern="[1-9A-HJ-NP-Za-km-z]{32,44}" value={payee} onChange={e => setPayee(e.target.value)} /></label>
      </>}
      <button type="submit" disabled={busy}>{busy ? "Reading evidence…" : "Start live run · metered"}</button>
      </>}
    </form>
    <div role="status">{message}</div>
    {events.length > 0 && <ol className="claims" aria-label="Live activity" aria-live="polite">
      {events.map(e => <li key={e.seq}><strong>{e.phase} {e.action}</strong> {e.detail}
        {e.review?.rejected.map(r => <p key={r.claim_id}>{r.reason} {r.correction}</p>)}
        {e.observations?.map(o => <p key={o.id}>{o.text}</p>)}
      </li>)}</ol>}
    {result && <><Stamp kind="live" /> {result.request?.payment && <Stamp kind="hypothetical" />} <strong>{result.verification_status} · {result.status}</strong>
      <p>{result.latency_ms} ms · {result.provider === "nvidia" ? `${result.nvidia_requests} NVIDIA requests · USD cost unavailable` : `$${result.openai_cost_usd} model usage`}</p>
      {result.outstanding_reservation_usd && /[1-9]/.test(result.outstanding_reservation_usd) && <p>Pending reservation: ${result.outstanding_reservation_usd}</p>}
      {report(result)}</>}
  </details>;
}
