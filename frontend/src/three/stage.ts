import * as THREE from "three";

export interface StageContext {
  renderer: THREE.WebGLRenderer;
  scene: THREE.Scene;
  width: number;
  height: number;
  reduced: boolean;
}

export interface StageScene {
  camera: THREE.Camera;
  /** Advance by `dt` seconds; `t` is seconds since mount. */
  update(t: number, dt: number): void;
  resize(width: number, height: number): void;
  dispose?(): void;
}

export interface StageOptions {
  /** Keep rendering while offscreen (only the intro needs this). */
  alwaysOn?: boolean;
  /** Render a single settled frame instead of animating. */
  reduced?: boolean;
  /** Clear colour; transparent when omitted. */
  clear?: string;
  /** Advance simulated time by this many seconds before the first frame. */
  startAt?: number;
  /** Set false to advance scene time by capped frame steps instead of the wall clock. */
  wallClock?: boolean;
}

export function webglAvailable(): boolean {
  try {
    const canvas = document.createElement("canvas");
    return !!(canvas.getContext("webgl2") ?? canvas.getContext("webgl"));
  } catch {
    return false;
  }
}

function disposeTree(root: THREE.Object3D) {
  root.traverse((obj) => {
    const mesh = obj as THREE.Mesh;
    mesh.geometry?.dispose();
    const material = mesh.material as THREE.Material | THREE.Material[] | undefined;
    if (Array.isArray(material)) material.forEach((m) => m.dispose());
    else material?.dispose();
  });
}

/**
 * Owns one renderer for one container. Pauses offscreen and while the tab is hidden, renders a
 * single frame under reduced motion and releases every GPU resource on teardown.
 */
export function mountStage(
  container: HTMLElement,
  build: (ctx: StageContext) => StageScene,
  options: StageOptions = {},
): { dispose: () => void; renderOnce: () => void } | null {
  if (!webglAvailable()) return null;
  const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: !options.clear, powerPreference: "high-performance" });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
  renderer.outputColorSpace = THREE.SRGBColorSpace;
  if (options.clear) renderer.setClearColor(options.clear, 1);
  else renderer.setClearColor(0x000000, 0);
  const canvas = renderer.domElement;
  canvas.setAttribute("aria-hidden", "true");
  canvas.style.display = "block";
  canvas.style.width = "100%";
  canvas.style.height = "100%";
  container.appendChild(canvas);

  const scene = new THREE.Scene();
  const rect = container.getBoundingClientRect();
  const ctx: StageContext = {
    renderer,
    scene,
    width: Math.max(1, rect.width),
    height: Math.max(1, rect.height),
    reduced: !!options.reduced,
  };
  const stage = build(ctx);
  renderer.setSize(ctx.width, ctx.height, false);
  stage.resize(ctx.width, ctx.height);

  let t = options.startAt ?? 0;
  let last = performance.now();
  let frame = 0;
  let visible = true;
  let disposed = false;

  const draw = () => renderer.render(scene, stage.camera);
  const loop = (now: number) => {
    frame = 0;
    if (disposed) return;
    // Scene time follows the wall clock so choreography keeps its timing on slow devices; the step
    // handed to springs is capped so a dropped frame never makes them jump.
    const elapsed = (now - last) / 1000;
    const dt = Math.min(0.05, elapsed);
    last = now;
    t += options.wallClock === false ? dt : elapsed;
    stage.update(t, dt);
    draw();
    schedule();
  };
  const schedule = () => {
    if (disposed || frame || options.reduced) return;
    if (!options.alwaysOn && (!visible || document.hidden)) return;
    last = performance.now();
    frame = requestAnimationFrame(loop);
  };

  const renderOnce = () => {
    stage.update(t, 0);
    draw();
  };

  const resizeObserver = new ResizeObserver((entries) => {
    const box = entries[0]?.contentRect;
    if (!box || box.width < 1 || box.height < 1) return;
    ctx.width = box.width;
    ctx.height = box.height;
    renderer.setSize(box.width, box.height, false);
    stage.resize(box.width, box.height);
    if (options.reduced) renderOnce();
  });
  resizeObserver.observe(container);

  const intersection = new IntersectionObserver(([entry]) => {
    visible = !!entry?.isIntersecting;
    schedule();
  });
  intersection.observe(container);
  const onVisibility = () => schedule();
  document.addEventListener("visibilitychange", onVisibility);

  if (options.reduced) renderOnce();
  else schedule();

  return {
    renderOnce,
    dispose() {
      disposed = true;
      if (frame) cancelAnimationFrame(frame);
      resizeObserver.disconnect();
      intersection.disconnect();
      document.removeEventListener("visibilitychange", onVisibility);
      stage.dispose?.();
      disposeTree(scene);
      renderer.dispose();
      renderer.forceContextLoss();
      canvas.remove();
    },
  };
}
