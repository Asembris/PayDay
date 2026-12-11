import { Fragment, useEffect, useState, type CSSProperties, type ReactNode } from "react";

// SVG engravings in the same curve family as the three.js seals: rosettes for medallions and
// phase-shifted sine strands for the rules that frame headers and the footer.

/** A closed rosette: radius r wobbling by a, k lobes, rotated by phase. */
export function rosette(cx: number, cy: number, r: number, a: number, k: number, phase = 0, steps = 360): string {
  let d = "";
  for (let i = 0; i <= steps; i++) {
    const t = (i / steps) * Math.PI * 2;
    const rr = r + a * Math.sin(k * t + phase);
    d += `${i ? "L" : "M"}${(cx + rr * Math.cos(t)).toFixed(2)},${(cy + rr * Math.sin(t)).toFixed(2)}`;
  }
  return d + "Z";
}

/** One sine strand across a band, used in multiples for a guilloché rule. */
function strand(width: number, mid: number, amp: number, period: number, phase: number): string {
  let d = "";
  for (let x = 0; x <= width; x += 4) {
    const y = mid + amp * Math.sin((x / period) * Math.PI * 2 + phase);
    d += `${x ? "L" : "M"}${x},${y.toFixed(2)}`;
  }
  return d;
}

/** Sets data-inview once the element first scrolls into view, so entrances run when seen. */
export function useInView<T extends Element>(margin = "0px 0px -10% 0px") {
  // A callback ref, so an element that mounts after a loading state is still observed.
  const [el, ref] = useState<T | null>(null);
  const [seen, setSeen] = useState(false);
  useEffect(() => {
    if (!el || seen) return;
    if (typeof IntersectionObserver === "undefined") {
      setSeen(true);
      return;
    }
    let settle = 0;
    // A page that is still loading is short enough to show its footer at once. Only count a sighting
    // once the reader has scrolled, or when the element is still in view after the page has settled.
    const io = new IntersectionObserver(
      (entries) => {
        window.clearTimeout(settle);
        if (!entries.some((e) => e.isIntersecting)) return;
        if (window.scrollY > 24) {
          setSeen(true);
          io.disconnect();
        } else {
          settle = window.setTimeout(() => setSeen(true), 2500);
        }
      },
      { rootMargin: margin },
    );
    io.observe(el);
    return () => {
      window.clearTimeout(settle);
      io.disconnect();
    };
  }, [el, margin, seen]);
  return { ref, seen };
}

/**
 * A medallion of nested rosettes that engraves itself (each ring's stroke is drawn in turn) and
 * then turns very slowly. The lobe count makes each page's plate its own.
 */
export function Medallion({ lobes, size = 168, className = "" }: { lobes: number; size?: number; className?: string }) {
  const c = 50;
  const rings = [
    { r: 41, a: 4.2, k: lobes * 3, copies: 3 },
    { r: 30, a: 6.5, k: lobes * 2, copies: 4 },
    { r: 17, a: 5.5, k: lobes, copies: 5 },
  ];
  return (
    <svg className={`medallion ${className}`} viewBox="0 0 100 100" width={size} height={size} aria-hidden="true">
      <circle className="medallion-rim" cx={c} cy={c} r={48.5} pathLength={1} />
      <circle className="medallion-rim medallion-rim-inner" cx={c} cy={c} r={46.6} pathLength={1} />
      {rings.map((ring, ri) => (
        <g key={ri} className={`medallion-ring medallion-ring-${ri}`}>
          {Array.from({ length: ring.copies }, (_, i) => (
            <path
              key={i}
              d={rosette(c, c, ring.r, ring.a, ring.k, (i / ring.copies) * ((Math.PI * 2) / ring.k))}
              pathLength={1}
              style={{ "--n": ri * 4 + i } as CSSProperties}
            />
          ))}
        </g>
      ))}
    </svg>
  );
}

/** A guilloché rule: several sine strands drawn left to right, then drifting very slowly. */
export function WaveRule({ strands = 5, className = "" }: { strands?: number; className?: string }) {
  const width = 1600;
  const period = 64;
  // Two periods of overdraw let the drift loop seamlessly by translating exactly one period.
  const paths = Array.from({ length: strands }, (_, i) => strand(width + period * 2, 9, 6 - i * 0.6, period, (i / strands) * Math.PI));
  return (
    <svg className={`wave-rule ${className}`} viewBox={`0 0 ${width} 18`} preserveAspectRatio="xMinYMid slice" aria-hidden="true">
      <g className="wave-rule-drift">
        {paths.map((d, i) => (
          <path key={i} d={d} pathLength={1} style={{ "--n": i } as CSSProperties} />
        ))}
      </g>
    </svg>
  );
}

/** Splits a heading into words that rise from beneath a baseline mask, one after another. */
export function RisingWords({ text }: { text: string }) {
  const words = text.split(" ");
  return (
    <>
      <span className="visually-hidden">{text}</span>
      <span aria-hidden="true" className="rise">
        {words.map((w, i) => (
          <Fragment key={i}>
            <span className="rise-mask">
              <span className="rise-word" style={{ "--i": i } as CSSProperties}>
                {w}
              </span>
            </span>
            {i < words.length - 1 ? " " : ""}
          </Fragment>
        ))}
      </span>
    </>
  );
}

/** The page header shared by every primary view. */
export function ViewHead({
  title,
  lobes,
  stamps,
  children,
}: {
  title: string;
  lobes: number;
  stamps?: ReactNode;
  children?: ReactNode;
}) {
  return (
    <header className="view-head view-plate">
      <div className="view-plate-copy">
        {stamps && <p className="view-stamps">{stamps}</p>}
        <h1 className="display-s">
          <RisingWords text={title} />
        </h1>
        <div className="view-plate-lede">{children}</div>
      </div>
      <Medallion lobes={lobes} className="view-plate-medallion" />
      <WaveRule className="view-plate-rule" />
    </header>
  );
}
