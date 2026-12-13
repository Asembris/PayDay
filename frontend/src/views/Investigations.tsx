import { LiveInvestigation } from "../components/LiveInvestigation";
import type React from "react";
import { useCallback, useEffect, useId, useMemo, useRef, useState } from "react";
import { finalSettlement } from "../lib/settlement";
import { api } from "../api/client";
import type { Claim, InvestigationResult, Review } from "../api/types";
import { Cite, pick } from "../components/Evidence";
import { EffectsTable } from "../components/Effects";
import { Stamp } from "../components/Provenance";
import { CoinGeckoCredit } from "../components/Shell";
import { Stage } from "../components/Stage";
import { Loading, Problem, TONE, Verdict } from "../components/ui";
import { FEATURED, metaFor } from "../lib/catalog";
import { readinessLabel, seconds, sentence, usd } from "../lib/format";
import { href } from "../lib/router";
import {
  buildGraph,
  LANES,
  totals,
  type TraceGraph,
  type TraceNode,
  type TraceTotals,
} from "../lib/trace";
import { useAsync, useReducedMotion } from "../lib/useAsync";
import {
  LATTICE,
  latticeScene,
  type LatticeController,
} from "../three/latticeScene";
import { rosette, ViewHead } from "../components/Engraving";

const SPEEDS = [1, 2, 4] as const;

function verdictColor(status: string) {
  if (status.startsWith("verified") || status.startsWith("ready"))
    return "#a8863a";
  if (status === "blocked") return "#a83a2c";
  return "#1a2a33";
}

export default function Investigations({ id }: { id?: string }) {
  const catalog = useAsync(() => api.recordedCatalog(), []);
  const ids = catalog.status === "ready" ? catalog.data : [];
  // Links may carry a short prefix; resolve it against the catalog before fetching anything.
  const wanted = id ?? FEATURED;
  const selected =
    ids.find((x) => x === wanted) ??
    ids.find((x) => x.startsWith(wanted)) ??
    (id ? undefined : ids[0]);
  return (
    <div className="view investigations">
      <ViewHead title="Investigations" lobes={7}>
        <p className="lede">
          The archive holds LangGraph investigations on mainnet data,
          replayed at the pace it happened. The planner chooses one tool at a
          time. The archive includes rejected routes and early runs that predate
          independent review. OpenAI runs were recorded December 11, 2026,
          and NVIDIA runs December 13, 2026.
        </p>
      </ViewHead>
      <LiveInvestigation report={result => <Outcome result={result} />} />
      <div className="inv-layout">
        <nav className="inv-index" aria-label="Recorded investigations">
          {catalog.status === "loading" && <Loading what="recordings" />}
          {catalog.status === "error" && (
            <Problem what="recordings" error={catalog.error} />
          )}
          {catalog.status === "ready" && (
            <RecordIndex ids={ids} selected={selected} />
          )}
        </nav>
        <div className="inv-main">
          {selected && <Theater key={selected} id={selected} />}
          {catalog.status === "ready" && id && !selected && (
            <Problem
              what="this investigation"
              error={`No recorded run matches “${id}”. Choose one from the list.`}
            />
          )}
        </div>
      </div>
    </div>
  );
}

function RecordIndex({ ids, selected }: { ids: string[]; selected?: string }) {
  const groups = new Map<string, string[]>();
  for (const id of [...ids].sort(
    (a, b) => metaFor(a).order - metaFor(b).order,
  )) {
    const g = metaFor(id).group;
    groups.set(g, [...(groups.get(g) ?? []), id]);
  }
  const reduced = useReducedMotion();
  const scroller = useRef<HTMLDivElement>(null);
  const marker = useRef<HTMLSpanElement>(null);
  const plate = useRef<HTMLSpanElement>(null);
  const thumb = useRef<HTMLSpanElement>(null);
  const tick = useRef<HTMLSpanElement>(null);
  const plateShown = useRef(false);
  const [edges, setEdges] = useState({
    top: false,
    bottom: false,
    overflow: false,
  });

  // Rail, edge fades and the selected-record tick all follow the list's own scroll position.
  const measure = useCallback(() => {
    const box = scroller.current;
    if (!box) return;
    const { scrollTop, scrollHeight, clientHeight } = box;
    const overflow = scrollHeight > clientHeight + 2;
    const top = scrollTop > 4;
    const bottom = scrollTop + clientHeight < scrollHeight - 4;
    setEdges((e) =>
      e.top === top && e.bottom === bottom && e.overflow === overflow
        ? e
        : { top, bottom, overflow },
    );
    const rail = clientHeight - 16;
    if (thumb.current && overflow) {
      const h = Math.max(28, (clientHeight / scrollHeight) * rail);
      const y = (scrollTop / (scrollHeight - clientHeight)) * (rail - h);
      thumb.current.style.height = `${h}px`;
      thumb.current.style.transform = `translateY(${y}px)`;
    }
    const current = box.querySelector<HTMLElement>('a[aria-current="page"]');
    if (tick.current && current && overflow) {
      const mid = current.offsetTop + current.offsetHeight / 2;
      tick.current.style.transform = `translateY(${(mid / scrollHeight) * rail}px)`;
    }
  }, []);

  // Slide the foil marker to the selected record, and bring it into view inside the list only.
  useEffect(() => {
    const box = scroller.current;
    const el = box?.querySelector<HTMLElement>('a[aria-current="page"]');
    const m = marker.current;
    if (!box || !m) return;
    if (!el) {
      m.style.opacity = "0";
      return;
    }
    const first = m.style.opacity !== "1";
    if (first) m.style.transition = "none";
    m.style.opacity = "1";
    m.style.transform = `translateY(${el.offsetTop}px)`;
    m.style.height = `${el.offsetHeight}px`;
    if (first) requestAnimationFrame(() => (m.style.transition = ""));
    const top = el.offsetTop;
    if (
      top < box.scrollTop + 24 ||
      top + el.offsetHeight > box.scrollTop + box.clientHeight - 24
    ) {
      box.scrollTo?.({
        top: Math.max(0, top - box.clientHeight / 3),
        behavior: first || reduced ? "auto" : "smooth",
      });
    }
    measure();
  }, [selected, ids.length, measure, reduced]);

  useEffect(() => {
    const box = scroller.current;
    if (!box) return;
    if (typeof ResizeObserver === "undefined") return;
    const ro = new ResizeObserver(() => {
      measure();
      const el = box.querySelector<HTMLElement>('a[aria-current="page"]');
      if (el && marker.current) {
        marker.current.style.transform = `translateY(${el.offsetTop}px)`;
        marker.current.style.height = `${el.offsetHeight}px`;
      }
    });
    ro.observe(box);
    return () => ro.disconnect();
  }, [measure]);

  // One highlight travels between records under a fine pointer, instead of each row lighting up alone.
  const follow = (target: EventTarget | null) => {
    const a = (target as HTMLElement | null)?.closest?.("a");
    const p = plate.current;
    if (!p || !a || !scroller.current?.contains(a)) return;
    if (!plateShown.current) p.dataset.instant = "";
    p.style.transform = `translateY(${a.offsetTop}px)`;
    p.style.height = `${a.offsetHeight}px`;
    p.style.opacity = "1";
    if (!plateShown.current)
      requestAnimationFrame(() => delete p.dataset.instant);
    plateShown.current = true;
  };
  const leave = () => {
    if (plate.current) plate.current.style.opacity = "0";
    plateShown.current = false;
  };

  const onKey = (e: React.KeyboardEvent) => {
    const links = [
      ...(scroller.current?.querySelectorAll<HTMLAnchorElement>("a[href]") ??
        []),
    ];
    const at = links.indexOf(document.activeElement as HTMLAnchorElement);
    if (at < 0) return;
    const to =
      e.key === "ArrowDown"
        ? Math.min(links.length - 1, at + 1)
        : e.key === "ArrowUp"
          ? Math.max(0, at - 1)
          : e.key === "Home"
            ? 0
            : e.key === "End"
              ? links.length - 1
              : -1;
    if (to < 0) return;
    e.preventDefault();
    links[to]!.focus();
    links[to]!.scrollIntoView({ block: "nearest" });
  };

  return (
    <div
      className="inv-index-frame"
      data-top={edges.top || undefined}
      data-bottom={edges.bottom || undefined}
      data-overflow={edges.overflow || undefined}
    >
      <div
        className="inv-scroll"
        ref={scroller}
        onScroll={measure}
        onPointerOver={(e) => e.pointerType === "mouse" && follow(e.target)}
        onPointerLeave={leave}
        onKeyDown={onKey}
      >
        <span className="inv-plate" ref={plate} aria-hidden="true" />
        <span className="inv-marker" ref={marker} aria-hidden="true" />
        {[...groups].map(([group, list]) => (
          <div key={group} className="inv-group">
            <h2 className="inv-group-title">
              {group}
              <span className="inv-group-count">{list.length}</span>
            </h2>
            <ul>
              {list.map((rid) => {
                const m = metaFor(rid);
                return (
                  <li key={rid}>
                    <a
                      href={href({ view: "investigations", id: rid })}
                      aria-current={rid === selected ? "page" : undefined}
                    >
                      <span className="inv-title">{m.title}</span>
                      <span className="inv-stamps">
                        {m.provenance.map((p) => (
                          <Stamp key={p} kind={p} />
                        ))}
                      </span>
                    </a>
                  </li>
                );
              })}
            </ul>
          </div>
        ))}
        <p className="inv-index-note">
          {ids.length} recordings in the repository. Replays are free.
          Live runs require operator authorization and are metered.
        </p>
      </div>
      <span className="inv-fade inv-fade-top" aria-hidden="true" />
      <span className="inv-fade inv-fade-bottom" aria-hidden="true" />
      <span className="inv-rail" aria-hidden="true">
        <span className="inv-thumb" ref={thumb} />
        <span className="inv-tick" ref={tick} />
      </span>
    </div>
  );
}

function Theater({ id }: { id: string }) {
  const state = useAsync(() => api.recorded(id), [id]);
  if (state.status === "loading")
    return <Loading what="the investigation record" />;
  if (state.status === "error")
    return <Problem what="the investigation" error={state.error} />;
  return <Replay id={id} result={state.data} />;
}

function Replay({ id, result }: { id: string; result: InvestigationResult }) {
  const meta = metaFor(id);
  const graph = useMemo(() => buildGraph(result), [result]);
  const t = useMemo(() => totals(result), [result]);
  const reduced = useReducedMotion();
  const controller = useRef<Partial<LatticeController>>({}).current;
  const [playhead, setPlayhead] = useState(reduced ? graph.duration : 0);
  const [playing, setPlaying] = useState(!reduced);
  const [speed, setSpeed] = useState<(typeof SPEEDS)[number]>(2);
  const [selected, setSelected] = useState<string | null>(null);
  const [hover, setHover] = useState<string | null>(null);
  const head = useRef(playhead);

  useEffect(() => {
    controller.setPlayhead?.(head.current);
  });

  // Playback clock: the playhead lives in a ref at frame rate; React sees it ten times a second.
  useEffect(() => {
    if (!playing) return;
    let raf = 0;
    let last = performance.now();
    let lastCommit = 0;
    const tick = (now: number) => {
      head.current = Math.min(
        graph.duration,
        head.current + (now - last) * speed,
      );
      last = now;
      controller.setPlayhead?.(head.current);
      if (now - lastCommit > 100 || head.current >= graph.duration) {
        lastCommit = now;
        setPlayhead(head.current);
      }
      if (head.current >= graph.duration) {
        setPlaying(false);
        return;
      }
      raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, [playing, speed, graph.duration, controller]);

  const seek = useCallback(
    (ms: number) => {
      head.current = Math.max(0, Math.min(graph.duration, ms));
      controller.setPlayhead?.(head.current);
      setPlayhead(head.current);
    },
    [graph.duration, controller],
  );

  const select = useCallback(
    (nid: string | null) => {
      setSelected(nid);
      controller.setSelected?.(nid);
    },
    [controller],
  );

  const visible = graph.nodes.filter((n) => n.ms <= playhead);
  const current = selected
    ? graph.nodes.find((n) => n.id === selected)
    : visible[visible.length - 1];
  const done = playhead >= graph.duration;
  const status =
    result.verification_status && result.verification_status !== "unverified"
      ? result.verification_status
      : null;

  return (
    <article className="replay" aria-labelledby="replay-title">
      <header className="replay-head">
        <div>
          <p className="replay-stamps">
            {!meta.provenance.includes("recorded") && <Stamp kind="recorded" />}
            {meta.provenance.map((p) => (
              <Stamp key={p} kind={p} />
            ))}
          </p>
          <h2 id="replay-title" className="replay-title">
            {meta.title}
          </h2>
          <p className="replay-question">{meta.question}</p>
          {meta.caseId && (
            <p>
              <a href={href({ view: "case", id: meta.caseId })}>
                Open the case file{meta.provenance.includes("historical") && " and its held-out outcome"}
              </a>
            </p>
          )}
        </div>
        <RunCertificate
          result={result}
          totals={t}
          status={status}
          progress={graph.duration ? playhead / graph.duration : 1}
        />
      </header>

      <section className="theater" aria-label="Investigation replay">
        <Stage
          className="lattice"
          build={latticeScene(graph, verdictColor(result.status), controller)}
          deps={[graph]}
          onPointerMove={(e) => {
            const r = e.currentTarget.getBoundingClientRect();
            const hit =
              controller.pick?.(e.clientX - r.left, e.clientY - r.top) ?? null;
            if (hit !== hover) {
              setHover(hit);
              controller.setHover?.(hit);
            }
          }}
          onPointerLeave={() => {
            setHover(null);
            controller.setHover?.(null);
          }}
          onClick={(e) => {
            const r = e.currentTarget.getBoundingClientRect();
            const hit = controller.pick?.(
              e.clientX - r.left,
              e.clientY - r.top,
            );
            if (hit) select(hit);
          }}
        >
          <ol className="lanes" aria-hidden="true">
            {LANES.map((l, i) => (
              <li
                key={l.key}
                style={{
                  top: `calc(${LATTICE.top}px + (100% - ${LATTICE.top + LATTICE.bottom}px) * ${(i + 0.5) / LANES.length})`,
                }}
              >
                {l.label}
              </li>
            ))}
          </ol>
          {hover && <HoverTag graph={graph} id={hover} />}
          <p className="theater-legend" aria-hidden="true">
            <span className="lg lg-tool">Tool result</span>
            <span className="lg lg-market">CoinGecko read</span>
            <span className="lg lg-block">Rejected</span>
            {t.astra > 0 && <span className="lg lg-astra">Astra decision</span>}
          </p>
        </Stage>

        <div className="transport">
          <button
            type="button"
            className="btn btn-primary transport-play"
            onClick={() => {
              if (done) seek(0);
              setPlaying((p) => (done ? true : !p));
            }}
          >
            {playing ? "Pause" : done ? "Replay" : "Play"}
          </button>
          <div
            className="segmented"
            role="radiogroup"
            aria-label="Playback speed"
          >
            {SPEEDS.map((s) => (
              <button
                key={s}
                type="button"
                role="radio"
                aria-checked={speed === s}
                onClick={() => setSpeed(s)}
              >
                {s}×
              </button>
            ))}
          </div>
          <label className="scrub">
            <span className="visually-hidden">Replay position</span>
            <input
              type="range"
              min={0}
              max={graph.duration}
              step={10}
              value={Math.round(playhead)}
              onChange={(e) => {
                setPlaying(false);
                seek(Number(e.target.value));
              }}
              style={
                {
                  "--fill": `${(playhead / graph.duration) * 100}%`,
                } as React.CSSProperties
              }
              aria-valuetext={`${seconds(playhead)} of ${seconds(graph.duration)}`}
            />
          </label>
          <span className="transport-time num" aria-hidden="true">
            {seconds(playhead)} / {seconds(graph.duration)}
          </span>
          <button
            type="button"
            className="btn btn-quiet"
            onClick={() => {
              setPlaying(false);
              seek(graph.duration);
            }}
          >
            Jump to verdict
          </button>
        </div>
      </section>

      <div className="replay-body">
        <EventLog
          graph={graph}
          visible={visible}
          selected={current?.id ?? null}
          onSelect={select}
        />
        <NodeDetail node={current ?? null} result={result} />
      </div>

      {done ? (
        <Outcome result={result} />
      ) : (
        <p className="pending-outcome">
          The report, its review and the simulated balance changes appear when
          the replay reaches its verdict.
        </p>
      )}
    </article>
  );
}

function HoverTag({ graph, id }: { graph: TraceGraph; id: string }) {
  const n = graph.nodes.find((x) => x.id === id);
  if (!n) return null;
  return (
    <p className="hover-tag" role="status">
      <strong>{n.label}</strong> at {seconds(n.ms)}. Click to inspect.
    </p>
  );
}

const PHASE_NOTE: Partial<Record<TraceNode["kind"], string>> = {
  blocked: "Rejected",
  "review-reject": "Review rejected a claim",
  "review-pass": "Review passed",
  revise: "Revision",
  verdict: "Verdict",
};

function EventLog({
  graph,
  visible,
  selected,
  onSelect,
}: {
  graph: TraceGraph;
  visible: TraceNode[];
  selected: string | null;
  onSelect: (id: string) => void;
}) {
  const list = useRef<HTMLOListElement>(null);
  useEffect(() => {
    // Keep the current entry in view by scrolling the log itself, never the page.
    const box = list.current;
    const el = box?.querySelector<HTMLElement>('[aria-current="true"]');
    if (!box || !el) return;
    const top = el.offsetTop - box.offsetTop;
    if (top < box.scrollTop) box.scrollTop = top;
    else if (top + el.offsetHeight > box.scrollTop + box.clientHeight)
      box.scrollTop = top + el.offsetHeight - box.clientHeight;
  }, [selected, visible.length]);
  const latest = visible[visible.length - 1];
  return (
    <section className="event-log" aria-labelledby="log-title">
      <h3 id="log-title">
        Tool activity{" "}
        <span className="muted num">
          {visible.length} of {graph.nodes.length}
        </span>
      </h3>
      <p className="visually-hidden" aria-live="polite">
        {latest &&
        (latest.kind === "blocked" ||
          latest.kind.startsWith("review") ||
          latest.kind === "verdict")
          ? `${PHASE_NOTE[latest.kind]}: ${latest.label}`
          : ""}
      </p>
      <ol ref={list}>
        {visible.map((n) => (
          <li key={n.id} data-kind={n.kind}>
            <button
              type="button"
              aria-current={n.id === selected ? "true" : undefined}
              onClick={() => onSelect(n.id)}
            >
              <span className="ev-time num">{seconds(n.ms)}</span>
              <span className="ev-glyph" aria-hidden="true" />
              <span className="ev-text">
                <span className="ev-label">
                  {PHASE_NOTE[n.kind] && (
                    <span className="ev-flag">{PHASE_NOTE[n.kind]}</span>
                  )}
                  {n.label}
                </span>
                {n.intent && (
                  <span className="ev-intent">{sentence(n.intent)}</span>
                )}
              </span>
            </button>
          </li>
        ))}
      </ol>
    </section>
  );
}

function NodeDetail({
  node,
  result,
}: {
  node: TraceNode | null;
  result: InvestigationResult;
}) {
  if (!node) {
    return (
      <section className="node-detail empty">
        <p>
          Press Play. Each tool result appears in the lattice and in this log as
          the planner reaches it.
        </p>
      </section>
    );
  }
  const e = node.event;
  const decision = result.trace
    .filter(
      (x) => x.phase === "selected" && x.seq < e.seq && x.action === e.action,
    )
    .pop();
  const evIds = [
    ...(e.observations ?? []).flatMap((o) => o.evidence_ids),
    ...(e.evidence ?? []).map((x) => x.id),
  ];
  const evidence = pick([...result.evidence, ...(e.evidence ?? [])], evIds);
  return (
    <section
      className="node-detail"
      aria-labelledby="detail-title"
      data-kind={node.kind}
    >
      <p className="detail-when num">
        Step {e.seq} at {seconds(e.elapsed_ms)}
      </p>
      <h3 id="detail-title">{node.label}</h3>
      {decision?.decision && (
        <p className="detail-decision">
          {result.provider === "nvidia" ? "Lightning" : decision.call?.model.includes("astra") ? "Astra" : "Sol"} chose this
          to {decision.decision.intent.replace(/_/g, " ")}
          {decision.decision.references.length > 0 && (
            <>, citing {decision.decision.references.join(", ")}</>
          )}
          {decision.call && (
            <>
              . Decision took {seconds(decision.call.latency_ms)}
              {decision.call.cost_usd != null && ` and cost ${usd(decision.call.cost_usd, 6)}`}.
            </>
          )}
        </p>
      )}
      {node.kind === "blocked" && <p className="detail-block">{e.detail}</p>}
      {(e.observations ?? []).map((o) => (
        <div key={o.id} className="observation">
          <p className="obs-id">
            Observation {o.id}, {o.kind.replace(/_/g, " ")}
          </p>
          <p className="obs-text">{o.text}</p>
        </div>
      ))}
      {e.review && <ReviewNote review={e.review} />}
      {node.kind === "revise" && <p className="detail-block">{e.detail}</p>}
      {node.kind === "verdict" && (
        <p className="detail-verdict">
          Final status: {readinessLabel(e.detail ?? result.status)}.
        </p>
      )}
      <p className="detail-cite">
        <Cite title={`Evidence for ${node.label}`} items={evidence.items}>
          Inspect {evidence.items.length} source
          {evidence.items.length === 1 ? "" : "s"}
        </Cite>
        {node.kind === "market" && <CoinGeckoCredit compact />}
      </p>
    </section>
  );
}

function ReviewNote({ review }: { review: Review }) {
  if (!review.rejected.length)
    return (
      <p className="review-pass">
        Round {review.round}: every submitted claim accepted
        {review.call && (
          <>
            , in {seconds(review.call.latency_ms)}
            {review.call.cost_usd == null ? " with Nemotron Ultra" : ` for ${usd(review.call.cost_usd, 6)}`}
          </>
        )}
        .
      </p>
    );
  return (
    <div className="review-reject">
      {review.rejected.map((r) => (
        <div key={r.claim_id}>
          <p>
            Round {review.round} rejected claim <strong>{r.claim_id}</strong>{" "}
            for {r.reason.replace(/_/g, " ")}:
          </p>
          {r.rejected_claim && <blockquote className="struck">{r.rejected_claim.text}</blockquote>}
          <p>Correction requested: {r.correction}</p>
        </div>
      ))}
    </div>
  );
}

function claimEvidence(result: InvestigationResult, claim: Claim) {
  const exhibits = new Map(
    (result.verification_evidence ?? []).map((x) => [x.id, x]),
  );
  const ids = claim.evidence_ids.flatMap(
    (id) => exhibits.get(id)?.source_ids ?? [id],
  );
  return pick(result.evidence, ids);
}

function Outcome({ result }: { result: InvestigationResult }) {
  const title = useId();
  const check = finalSettlement(result);
  return (
    <section className="outcome" aria-labelledby={title}>
      <h3 id={title} className="outcome-title">
        The released report
      </h3>
      {result.report ? (
        <>
          <ol className="claims">
            {result.report.claims.map((c) => {
              const ev = claimEvidence(result, c);
              return (
                <li key={c.id}>
                  <p className="claim-section">{sentence(c.section)}</p>
                  <p className="claim-text">{c.text}</p>
                  <Cite
                    title={`Sources for claim “${c.id}”`}
                    items={ev.items}
                    missing={ev.missing}
                  >
                    {ev.items.length
                      ? `${ev.items.length} source${ev.items.length === 1 ? "" : "s"}`
                      : "Verification exhibit"}
                  </Cite>
                </li>
              );
            })}
          </ol>
          {result.report.next_actions.length > 0 && (
            <p className="next-actions">
              <strong>Next:</strong> {result.report.next_actions.join(" ")}
            </p>
          )}
        </>
      ) : (
        <p>
          No independently verified report was released for this run.
        </p>
      )}

      {result.blockers.length > 0 && (
        <div className="blockers">
          <h4>Why it stopped</h4>
          <ul>
            {result.blockers.map((b, i) => (
              <li key={i}>
                {typeof b !== "string" && b.code && <strong>{sentence(String(b.code))}. </strong>}
                {typeof b === "string" ? b : String(b.detail ?? b.reason ?? b.message ?? JSON.stringify(b))}
              </li>
            ))}
          </ul>
        </div>
      )}

      {(result.reviews ?? []).length > 0 && (
        <div className="reviews">
          <h4>Independent review</h4>
          {(result.reviews ?? []).map((r) => (
            <ReviewNote key={r.round} review={r} />
          ))}
        </div>
      )}

      {check?.effects && (
        <div className="sim">
          <h4>
            Simulated settlement <Stamp kind="simulated" />
          </h4>
          <EffectsTable check={check} />
        </div>
      )}
      {result.simulation && !check && (
        <p className="detail-block">
          Payment unverified. {result.simulation.checks.at(-1)?.blocked_reason ?? "No authoritative atomic payment receipt."}
        </p>
      )}
    </section>
  );
}

/**
 * The run's certificate. Its seal ring fills with the replay, then the verdict is struck in foil;
 * the facts beneath are fixed properties of the recording, shown from the first frame.
 */
function RunCertificate({
  result,
  totals: t,
  status,
  progress,
}: {
  result: InvestigationResult;
  totals: TraceTotals;
  status: string | null;
  progress: number;
}) {
  const tone = TONE[result.status] ?? "neutral";
  const done = progress >= 1;
  const nvidia = result.provider === "nvidia";
  const primaryShare = t.decisions ? (t.sol + t.lightning) / t.decisions : 0;
  const [secs, unit] = seconds(result.latency_ms).split(" ");
  const circumference = 2 * Math.PI * 44;
  return (
    <section className="certificate" data-tone={tone} data-done={done || undefined} aria-label="Run outcome">
      <div className="cert-top">
        <svg className="cert-seal" viewBox="0 0 100 100" aria-hidden="true">
          <circle className="cert-seal-track" cx="50" cy="50" r="44" />
          <circle
            className="cert-seal-progress"
            cx="50"
            cy="50"
            r="44"
            strokeDasharray={circumference}
            strokeDashoffset={circumference * (1 - Math.min(1, progress))}
          />
          <g className="cert-seal-rosette">
            {[0, 1, 2].map((i) => (
              <path key={i} d={rosette(50, 50, 27, 5, 9, (i / 3) * ((Math.PI * 2) / 9))} />
            ))}
          </g>
          <circle className="cert-seal-core" cx="50" cy="50" r="11" />
          <circle className="cert-seal-strike" cx="50" cy="50" r="44" />
        </svg>
        <div className="cert-verdict">
          <p className="cert-label">Outcome</p>
          <Verdict value={result.status} size="large" />
          <p className="cert-progress" aria-live="polite">
            {done ? "Replay complete, verdict as recorded" : `Replaying, ${Math.floor(progress * 100)}% of the run`}
          </p>
        </div>
      </div>
      <dl className="cert-facts">
        <div className="cert-fact">
          <dt>Review</dt>
          <dd className="cert-review" data-verified={status === "verified" || undefined}>
            {status ? sentence(status) : "Recorded before M6 review"}
          </dd>
        </div>
        <div className="cert-fact cert-fact-r">
          <dt>Elapsed</dt>
          <dd>
            <span className="cert-num">{secs}</span>
            <span className="cert-unit">{unit === "s" ? "seconds" : unit}</span>
          </dd>
        </div>
        <div className="cert-fact cert-fact-wide">
          <dt>Decisions</dt>
          <dd>
            <span className="cert-num">{t.decisions}</span>
            <span className="cert-split" aria-hidden="true">
              <span className="cert-split-sol" style={{ flexGrow: primaryShare }} />
              <span className="cert-split-astra" style={{ flexGrow: 1 - primaryShare }} />
            </span>
            <span className="cert-split-key">
              <span className="cert-key-sol">{nvidia ? `Lightning ${t.lightning}` : `Sol ${t.sol}`}</span>
              {!nvidia && <span className="cert-key-astra">Astra {t.astra}</span>}
            </span>
          </dd>
        </div>
        <div className="cert-fact">
          <dt>Tool rejections</dt>
          <dd data-some={t.blocked > 0 || undefined}>
            <span className="cert-num">{t.blocked}</span>
            {t.blocked > 0 && (
              <span className="cert-ticks" aria-hidden="true">
                {Array.from({ length: Math.min(t.blocked, 12) }, (_, i) => (
                  <span key={i} />
                ))}
              </span>
            )}
          </dd>
        </div>
        <div className="cert-fact cert-fact-r">
          <dt>{nvidia ? "NVIDIA requests" : "Model cost"}</dt>
          <dd>
            <span className="cert-num">{nvidia ? result.nvidia_requests : usd(result.openai_cost_usd, 4)}</span>
          </dd>
        </div>
      </dl>
    </section>
  );
}
