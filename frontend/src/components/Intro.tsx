import { useCallback, useEffect, useRef, useState } from "react";
import { introScene } from "../three/introScene";
import { mountStage } from "../three/stage";
import { useReducedMotion } from "../lib/useAsync";

const KEY = "payday.intro.seen";
const DURATION = 4000;

export function introSeen(): boolean {
  try {
    return sessionStorage.getItem(KEY) === "1";
  } catch {
    return false;
  }
}

function markSeen() {
  try {
    sessionStorage.setItem(KEY, "1");
  } catch {
    /* storage unavailable: the intro simply plays again next load */
  }
}

/** Four-second cinematic opening. Plays once per browser session and can be skipped at any time. */
export function Intro({ onDone }: { onDone: () => void }) {
  const stageRef = useRef<HTMLDivElement>(null);
  const skipRef = useRef<HTMLButtonElement>(null);
  const reduced = useReducedMotion();
  const [leaving, setLeaving] = useState(false);
  const finished = useRef(false);

  const finish = useCallback(() => {
    if (finished.current) return;
    finished.current = true;
    markSeen();
    setLeaving(true);
    window.setTimeout(() => {
      onDone();
      // Hand focus to the page the intro was covering, without scrolling it.
      requestAnimationFrame(() => document.getElementById("main")?.focus({ preventScroll: true }));
    }, reduced ? 150 : 560);
  }, [onDone, reduced]);

  useEffect(() => {
    const el = stageRef.current;
    if (!el) return;
    // Development only: ?introAt=2.4 freezes the cut at that second for visual inspection.
    const at = import.meta.env.DEV ? new URLSearchParams(window.location.search).get("introAt") : null;
    const frozen = at === null || at === "" ? NaN : Number(at);
    if (frozen >= 0 && frozen <= DURATION / 1000) {
      const still = mountStage(el, introScene, { alwaysOn: true, clear: "#14232b", reduced: true, startAt: frozen });
      el.parentElement?.style.setProperty("--intro-at", `${-frozen}s`);
      el.parentElement?.setAttribute("data-frozen", "");
      return () => still?.dispose();
    }
    // Reduced motion: a settled still of the engraved seal, held briefly, no camera travel.
    const stage = mountStage(el, introScene, { alwaysOn: true, wallClock: true, clear: "#14232b", reduced, startAt: reduced ? 3.6 : 0 });
    const timer = window.setTimeout(finish, reduced ? 1600 : DURATION);
    skipRef.current?.focus({ preventScroll: true });
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape" || e.key === "Enter" || e.key === " ") {
        e.preventDefault();
        finish();
      }
    };
    window.addEventListener("keydown", onKey);
    if (!stage) finish();
    return () => {
      window.clearTimeout(timer);
      window.removeEventListener("keydown", onKey);
      stage?.dispose();
    };
  }, [finish, reduced]);

  return (
    <div
      className="intro"
      data-leaving={leaving || undefined}
      data-reduced={reduced || undefined}
      role="dialog"
      aria-modal="true"
      aria-label="Payday opening sequence"
      onClick={finish}
    >
      <div className="intro-stage" ref={stageRef} />
      <div className="intro-title" aria-hidden="true">
        <span className="intro-word">Payday</span>
        <span className="intro-sub">Can this treasury pay what it owes? Proven, not asserted.</span>
      </div>
      <button
        ref={skipRef}
        type="button"
        className="intro-skip"
        onClick={(e) => {
          e.stopPropagation();
          finish();
        }}
      >
        Skip intro
      </button>
      <div className="intro-progress" aria-hidden="true" />
    </div>
  );
}
