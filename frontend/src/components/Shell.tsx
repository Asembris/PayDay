import type React from "react";
import {
  useCallback,
  useEffect,
  useLayoutEffect,
  useRef,
  useState,
  type ReactNode,
} from "react";
import { useReducedMotion } from "../lib/useAsync";
import { Medallion, useInView, WaveRule } from "./Engraving";
import { href, type Route } from "../lib/router";

const NAV: { route: Route; label: string }[] = [
  { route: { view: "overview" }, label: "Overview" },
  { route: { view: "investigations" }, label: "Investigations" },
  { route: { view: "funding" }, label: "Funding" },
  { route: { view: "settlement" }, label: "Settlement" },
  { route: { view: "verification" }, label: "Verification" },
  { route: { view: "markets" }, label: "Markets" },
];

function rosettePath(r: number, a: number, k: number, phase: number): string {
  const pts: string[] = [];
  for (let i = 0; i <= 240; i++) {
    const t = (i / 240) * Math.PI * 2;
    const rr = r + a * Math.sin(k * t + phase);
    pts.push(
      `${(16 + rr * Math.cos(t)).toFixed(2)},${(16 + rr * Math.sin(t)).toFixed(2)}`,
    );
  }
  return "M" + pts.join("L") + "Z";
}

/** The mark: a small engraved rosette, drawn from the same curve family as the 3D seals. */
export function Mark({ size = 28 }: { size?: number }) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 32 32"
      aria-hidden="true"
      className="mark"
    >
      {Array.from({ length: 7 }, (_, i) => (
        <path
          key={i}
          d={rosettePath(9, 3.2, 7, (i / 7) * ((Math.PI * 2) / 7))}
        />
      ))}
      <circle cx="16" cy="16" r="14.6" />
    </svg>
  );
}

export function CoinGeckoCredit({ compact }: { compact?: boolean }) {
  return (
    <a
      className={`gecko-credit${compact ? " compact" : ""}`}
      href="https://www.coingecko.com/en/api"
      target="_blank"
      rel="noreferrer"
    >
      <span className="gecko-dot" aria-hidden="true" />
      Price and market data powered by CoinGecko API
    </a>
  );
}

/**
 * Primary navigation. The active item is an ink pill drawn by a second, clipped copy of the list,
 * so text colour changes exactly where the pill edge passes rather than cross-fading per item.
 */
function Nav({ active }: { active: string }) {
  const scroller = useRef<HTMLDivElement>(null);
  const base = useRef<HTMLUListElement>(null);
  const ink = useRef<HTMLUListElement>(null);
  const hover = useRef<HTMLSpanElement>(null);
  const hoverShown = useRef(false);
  const placed = useRef(false);

  const place = useCallback(() => {
    const list = base.current;
    const overlay = ink.current;
    const a = list?.querySelector<HTMLElement>(`a[data-view="${active}"]`);
    if (!list || !overlay || !a) return;
    const right = list.scrollWidth - (a.offsetLeft + a.offsetWidth);
    const bottom = list.offsetHeight - (a.offsetTop + a.offsetHeight);
    if (!placed.current) overlay.style.transition = "none";
    overlay.style.clipPath = `inset(${a.offsetTop}px ${right}px ${bottom}px ${a.offsetLeft}px round 999px)`;
    if (!placed.current) {
      void overlay.offsetWidth;
      overlay.style.transition = "";
      placed.current = true;
    }
    // On narrow screens the capsule scrolls; keep the active item in view without moving the page.
    const box = scroller.current;
    if (box && box.scrollWidth > box.clientWidth) {
      const target = a.offsetLeft - (box.clientWidth - a.offsetWidth) / 2;
      box.scrollTo?.({ left: Math.max(0, target), behavior: "smooth" });
    }
  }, [active]);

  useLayoutEffect(place, [place]);

  useEffect(() => {
    const list = base.current;
    if (!list) return;
    if (typeof ResizeObserver === "undefined") return;
    const ro = new ResizeObserver(() => place());
    ro.observe(list);
    void document.fonts?.ready.then(() => place());
    return () => ro.disconnect();
  }, [place]);

  const follow = (target: EventTarget | null) => {
    const a = (target as HTMLElement | null)?.closest?.("a");
    const h = hover.current;
    if (!a || !h) return;
    if (!hoverShown.current) h.dataset.instant = "";
    h.style.transform = `translateX(${a.offsetLeft}px)`;
    h.style.width = `${a.offsetWidth}px`;
    h.style.opacity = a.dataset.view === active ? "0" : "1";
    if (!hoverShown.current)
      requestAnimationFrame(() => delete h.dataset.instant);
    hoverShown.current = true;
  };

  return (
    <nav aria-label="Primary" className="nav-wrap">
      <div
        className="nav-plate"
        ref={scroller}
        onPointerOver={(e) => e.pointerType === "mouse" && follow(e.target)}
        onPointerLeave={() => {
          if (hover.current) hover.current.style.opacity = "0";
          hoverShown.current = false;
        }}
      >
        <span className="nav-hover" ref={hover} aria-hidden="true" />
        <div className="nav-track">
          <ul className="nav" ref={base}>
            {NAV.map((n) => (
              <li key={n.label}>
                <a
                  href={href(n.route)}
                  data-view={n.route.view}
                  aria-current={active === n.route.view ? "page" : undefined}
                >
                  {n.label}
                </a>
              </li>
            ))}
          </ul>
          <ul className="nav nav-ink" ref={ink} aria-hidden="true">
            {NAV.map((n) => (
              <li key={n.label}>
                <span>{n.label}</span>
              </li>
            ))}
          </ul>
        </div>
      </div>
    </nav>
  );
}

/** Scroll-linked chrome: condensed masthead, a reading-progress hairline and a slowly turning mark. */
function useMastheadScroll(active: string) {
  const reduced = useReducedMotion();
  const [scrolled, setScrolled] = useState(false);
  const progress = useRef<HTMLSpanElement>(null);
  const mark = useRef<HTMLSpanElement>(null);
  const turns = useRef(0);
  const first = useRef(true);

  const paint = useCallback(() => {
    const y = window.scrollY;
    const max = document.documentElement.scrollHeight - window.innerHeight;
    setScrolled(y > 8);
    if (progress.current)
      progress.current.style.transform = `scaleX(${max > 0 ? Math.min(1, y / max) : 0})`;
    if (mark.current && !reduced)
      mark.current.style.transform = `rotate(${turns.current * 60 + y * 0.06}deg)`;
  }, [reduced]);

  useEffect(() => {
    let frame = 0;
    const onScroll = () => {
      cancelAnimationFrame(frame);
      frame = requestAnimationFrame(paint);
    };
    paint();
    window.addEventListener("scroll", onScroll, { passive: true });
    window.addEventListener("resize", onScroll);
    return () => {
      cancelAnimationFrame(frame);
      window.removeEventListener("scroll", onScroll);
      window.removeEventListener("resize", onScroll);
    };
  }, [paint]);

  // Each change of view turns the engraved mark by one lobe.
  useEffect(() => {
    if (first.current) {
      first.current = false;
      return;
    }
    turns.current += 1;
    paint();
  }, [active, paint]);

  return { scrolled, progress, mark };
}

export function Shell({
  route,
  children,
}: {
  route: Route;
  children: ReactNode;
}) {
  const active = route.view === "case" ? "overview" : route.view;
  const { scrolled, progress, mark } = useMastheadScroll(active);
  return (
    <div className="shell">
      <a className="skip-link" href="#main">
        Skip to content
      </a>
      <header className="masthead" data-scrolled={scrolled || undefined}>
        <a className="brand" href="#/" aria-label="Payday overview">
          <span className="brand-mark" ref={mark}>
            <Mark />
          </span>
          <span className="brand-word">Payday</span>
        </a>
        <Nav active={active} />
        <p className="masthead-note">
          <svg className="seal-icon" viewBox="0 0 20 20" aria-hidden="true">
            <circle cx="10" cy="10" r="8.5" />
            <circle cx="10" cy="10" r="6" />
            <path d="M7 10.2l2 2 4-4.4" />
          </svg>
          <span>
            <strong>Read-only</strong>
            <span className="masthead-note-sub">
              Never signs, never broadcasts
            </span>
          </span>
        </p>
        <span className="masthead-progress" ref={progress} aria-hidden="true" />
      </header>
      <main id="main" tabIndex={-1}>
        {children}
      </main>
      <Colophon />
    </div>
  );
}

const SOURCES: { name: string; role: string }[] = [
  { name: "Helius RPC", role: "Treasury balances, governance accounts and the bank simulation" },
  { name: "Jupiter", role: "Executable routes and quotes, never the size of a sale" },
  { name: "OpenAI", role: "Sol plans and Astra reviews the original runs" },
  { name: "NVIDIA", role: "Nemotron Lightning plans and Ultra reviews the experimental runs" },
];

/** The closing plate: a dark engraving that bookends the intro, drawn in when it scrolls into view. */
function Colophon() {
  const { ref, seen } = useInView<HTMLElement>("0px 0px -15% 0px");
  const reduced = useReducedMotion();
  return (
    <footer className="colophon" ref={ref} data-inview={seen || undefined}>
      <WaveRule strands={7} className="colophon-rule" />
      <Medallion lobes={11} className="colophon-watermark" />
      <div className="colophon-grid">
        <div className="colophon-brand colophon-col" style={{ "--c": 0 } as React.CSSProperties}>
          <p className="colophon-word">
            <Mark size={42} />
            Payday
          </p>
          <p className="colophon-pitch">Before a treasury pays, Payday proves it can.</p>
          <p>
            An autonomous payment-readiness agent for Solana DAO treasuries. It reads, prices, routes and simulates, and an
            independent model checks every claim. It never holds a signing key, never signs and never broadcasts.
          </p>
        </div>
        <nav className="colophon-col" aria-label="Footer" style={{ "--c": 1 } as React.CSSProperties}>
          <p className="colophon-label">Explore</p>
          <ul className="colophon-links">
            {NAV.map((n) => (
              <li key={n.label}>
                <a href={href(n.route)}>{n.label}</a>
              </li>
            ))}
          </ul>
        </nav>
        <div className="colophon-col" style={{ "--c": 2 } as React.CSSProperties}>
          <p className="colophon-label">Data and models</p>
          <div className="colophon-gecko">
            <CoinGeckoCredit />
            <p>Aggregate and on-chain prices, 24h volume, pool reserves and the hourly history behind every sale ceiling.</p>
          </div>
          <dl className="colophon-sources">
            {SOURCES.map((x) => (
              <div key={x.name}>
                <dt>{x.name}</dt>
                <dd>{x.role}</dd>
              </div>
            ))}
          </dl>
        </div>
        <div className="colophon-col" style={{ "--c": 3 } as React.CSSProperties}>
          <p className="colophon-label">Built for</p>
          <p>The CoinGecko × Superteam Long Tail hackathon, AI Agents track.</p>
          <a className="colophon-repo" href="https://github.com/Asembris/PayDay" target="_blank" rel="noreferrer">
            Source and recorded evidence on GitHub
          </a>
        </div>
      </div>
      <div className="colophon-base">
        <p>Every figure links to its source, and every outcome carries its provenance stamp.</p>
        <button
          type="button"
          className="to-top"
          onClick={() => {
            window.scrollTo({ top: 0, behavior: reduced ? "auto" : "smooth" });
            document.getElementById("main")?.focus({ preventScroll: true });
          }}
        >
          <Mark size={20} />
          Back to top
        </button>
      </div>
    </footer>
  );
}
