import { useEffect, useRef, useState, type ReactNode } from "react";
import { mountStage, type StageContext, type StageOptions, type StageScene } from "../three/stage";
import { useReducedMotion } from "../lib/useAsync";

interface Props {
  build: (ctx: StageContext) => StageScene;
  /** Rebuilds the scene when any of these change. */
  deps: readonly unknown[];
  className?: string;
  options?: StageOptions;
  fallback?: ReactNode;
  children?: ReactNode;
  onPointerMove?: (e: React.PointerEvent<HTMLDivElement>) => void;
  onPointerLeave?: () => void;
  onClick?: (e: React.MouseEvent<HTMLDivElement>) => void;
}

/** A Three.js stage owned by one element. Its HTML children are the accessible layer. */
export function Stage({ build, deps, className, options, fallback, children, onPointerMove, onPointerLeave, onClick }: Props) {
  const ref = useRef<HTMLDivElement>(null);
  const reduced = useReducedMotion();
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    const stage = mountStage(el, build, { reduced, ...options });
    setFailed(!stage);
    return () => stage?.dispose();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [reduced, ...deps]);
  return (
    <div
      className={`stage ${className ?? ""}`}
      onPointerMove={onPointerMove}
      onPointerLeave={onPointerLeave}
      onClick={onClick}
    >
      <div className="stage-canvas" ref={ref} />
      {failed && <div className="stage-fallback">{fallback ?? "3D view unavailable in this browser. All figures below are unaffected."}</div>}
      {children}
    </div>
  );
}
