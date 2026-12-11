import * as THREE from "three";
import { band, engravingMaterial, ring, type EngravingMaterial } from "./guilloche";
import type { StageContext, StageScene } from "./stage";
import type { TraceGraph, TraceNode } from "../lib/trace";

export const LATTICE = { left: 168, right: 64, top: 34, bottom: 34 };

/** Narrow theaters give the lane labels less room so the time axis keeps most of the width. */
export const latticeLeft = (width: number) => (width < 560 ? 110 : LATTICE.left);

export interface LatticeController {
  setPlayhead(ms: number): void;
  setSelected(id: string | null): void;
  setHover(id: string | null): void;
  /** Screen-space hit test in CSS pixels relative to the canvas. */
  pick(x: number, y: number): string | null;
  layout(): { x: (ms: number) => number; laneY: (lane: number) => number };
}

const COLORS: Record<TraceNode["kind"], string> = {
  tool: "#2e6b5b",
  market: "#4f8a2b",
  blocked: "#a83a2c",
  "review-pass": "#a8863a",
  "review-reject": "#a83a2c",
  revise: "#a83a2c",
  verdict: "#1a2a33",
};

const easeOut = (x: number) => 1 - Math.pow(1 - Math.min(1, Math.max(0, x)), 3);

/** Investigation lattice: lanes of tools across elapsed time, joined by cited observations. */
export function latticeScene(graph: TraceGraph, verdictColor: string, controller: Partial<LatticeController>) {
  return ({ scene, width, height }: StageContext): StageScene => {
    const camera = new THREE.OrthographicCamera(0, width, 0, -height, -100, 100);
    let w = width;
    let h = height;
    let playhead = 0;
    let overrun = 0;
    let lastT = 0;
    let selected: string | null = null;
    let hover: string | null = null;
    const lanes = 6;

    const left = latticeLeft(w);
    const x = (ms: number) => left + (ms / graph.duration) * (w - left - LATTICE.right);
    const laneY = (lane: number) => LATTICE.top + (lane + 0.5) * ((h - LATTICE.top - LATTICE.bottom) / lanes);

    // Lane rules: fine engraved baselines.
    const laneGroup = new THREE.Group();
    scene.add(laneGroup);
    const laneMat = new THREE.LineDashedMaterial({ color: "#1a2a33", transparent: true, opacity: 0.16, dashSize: 2, gapSize: 4 });
    const laneLines: THREE.Line[] = [];
    for (let i = 0; i < lanes; i++) {
      const line = new THREE.Line(new THREE.BufferGeometry(), laneMat);
      laneLines.push(line);
      laneGroup.add(line);
    }

    // Playhead: a graver's guide line.
    const headMat = new THREE.LineBasicMaterial({ color: "#a8863a", transparent: true, opacity: 0.9 });
    const head = new THREE.Line(new THREE.BufferGeometry(), headMat);
    scene.add(head);

    type NodeView = {
      node: TraceNode;
      group: THREE.Group;
      materials: EngravingMaterial[];
      halo: THREE.Line;
      haloMat: EngravingMaterial;
      shock?: THREE.Line;
      shockMat?: EngravingMaterial;
      cross?: THREE.LineSegments;
    };
    const views: NodeView[] = graph.nodes.map((node) => {
      const group = new THREE.Group();
      const color = node.kind === "verdict" ? verdictColor : COLORS[node.kind];
      const big = node.kind === "verdict" || node.kind.startsWith("review");
      const r = big ? 13 : 9.5;
      const lobes = node.kind === "market" ? 11 : node.kind === "blocked" ? 4 : big ? 16 : 7;
      const b = band({ radius: r, amplitude: r * 0.22, lobes, harmonic: lobes * 2, relief: r * 0.4, samples: 160 }, big ? 9 : 6, color, 0.85);
      group.add(b.group);
      const haloMat = engravingMaterial(color, 0);
      const halo = ring({ radius: r + 7, amplitude: 0.6, lobes: 24, samples: 160 }, haloMat);
      group.add(halo);
      const view: NodeView = { node, group, materials: b.materials, halo, haloMat };
      if (node.kind === "blocked" || node.kind === "review-reject" || node.kind === "revise") {
        const s = r * 1.25;
        const cross = new THREE.LineSegments(
          new THREE.BufferGeometry().setFromPoints([
            new THREE.Vector3(-s, -s, 1),
            new THREE.Vector3(s, s, 1),
            new THREE.Vector3(-s, s, 1),
            new THREE.Vector3(s, -s, 1),
          ]),
          new THREE.LineBasicMaterial({ color: "#a83a2c", transparent: true, opacity: 0 }),
        );
        group.add(cross);
        view.cross = cross;
        view.shockMat = engravingMaterial("#a83a2c", 0);
        view.shock = ring({ radius: r + 2, amplitude: 0, lobes: 1, samples: 96 }, view.shockMat);
        group.add(view.shock);
      }
      scene.add(group);
      return view;
    });
    const byId = new Map(views.map((v) => [v.node.id, v]));

    type EdgeView = { line: THREE.Line; mat: EngravingMaterial; to: NodeView; from: NodeView; astra: boolean };
    const edges: EdgeView[] = [];
    for (const e of graph.edges) {
      const from = byId.get(e.from);
      const to = byId.get(e.to);
      if (!from || !to) continue;
      const mat = engravingMaterial(e.astra ? "#a8863a" : "#1a2a33", e.astra ? 0.75 : 0.3);
      const line = new THREE.Line(new THREE.BufferGeometry(), mat);
      scene.add(line);
      edges.push({ line, mat, from, to, astra: e.astra });
    }

    const layout = () => {
      for (let i = 0; i < lanes; i++) {
        const y = -laneY(i);
        laneLines[i]!.geometry.setFromPoints([new THREE.Vector3(latticeLeft(w) - 8, y, -1), new THREE.Vector3(w - LATTICE.right + 8, y, -1)]);
        laneLines[i]!.computeLineDistances();
      }
      for (const v of views) v.group.position.set(x(v.node.ms), -laneY(v.node.lane), 0);
      for (const e of edges) {
        const a = e.from.group.position;
        const b = e.to.group.position;
        const mid = new THREE.Vector3((a.x + b.x) / 2, (a.y + b.y) / 2 + Math.min(40, Math.abs(b.x - a.x) * 0.18), -0.5);
        const pts = new THREE.QuadraticBezierCurve3(a.clone(), mid, b.clone()).getPoints(40);
        e.line.geometry.dispose();
        e.line.geometry = new THREE.BufferGeometry().setFromPoints(pts);
        e.line.geometry.setAttribute("along", new THREE.BufferAttribute(Float32Array.from(pts, (_, i) => i / 40), 1));
      }
    };
    layout();

    Object.assign(controller, {
      setPlayhead: (ms: number) => (playhead = ms),
      setSelected: (id: string | null) => (selected = id),
      setHover: (id: string | null) => (hover = id),
      pick: (px: number, py: number) => {
        let best: string | null = null;
        let bestD = 18 * 18;
        for (const v of views) {
          if (v.node.ms > playhead) continue;
          const dx = v.group.position.x - px;
          const dy = -v.group.position.y - py;
          const d = dx * dx + dy * dy;
          if (d < bestD) {
            bestD = d;
            best = v.node.id;
          }
        }
        return best;
      },
      layout: () => ({ x, laneY }),
    } satisfies LatticeController);

    return {
      camera,
      resize(nw, nh) {
        w = nw;
        h = nh;
        camera.right = nw;
        camera.bottom = -nh;
        camera.updateProjectionMatrix();
        layout();
      },
      update(t) {
        // Once the playhead parks at the end, keep the last nodes' entrances running on scene time,
        // otherwise anything recorded at the final instant would never finish appearing.
        overrun = playhead >= graph.duration ? overrun + Math.max(0, t - lastT) * 1000 : 0;
        lastT = t;
        const clock = playhead + overrun;
        const px = x(Math.min(playhead, graph.duration));
        head.geometry.setFromPoints([new THREE.Vector3(px, -LATTICE.top + 10, 2), new THREE.Vector3(px, -(h - LATTICE.bottom + 6), 2)]);
        for (const v of views) {
          // 0..1 over the 600 ms that follow the playhead reaching this node.
          const age = (clock - v.node.ms) / 600;
          const k = easeOut(age);
          const shown = age >= 0;
          v.group.visible = shown;
          if (!shown) continue;
          for (const m of v.materials) {
            m.uniforms.uProgress!.value = k;
            m.uniforms.uHead!.value = 1 - k;
          }
          v.group.scale.setScalar(0.7 + 0.3 * k);
          v.group.rotation.y = Math.sin(t * 0.6 + v.node.seq) * 0.5;
          v.group.rotation.z = t * 0.15 * (v.node.seq % 2 ? 1 : -1);
          const focus = v.node.id === selected ? 1 : v.node.id === hover ? 0.6 : 0;
          v.haloMat.uniforms.uOpacity!.value = focus * 0.9;
          v.halo.rotation.z = -t * 0.4;
          if (v.cross) (v.cross.material as THREE.LineBasicMaterial).opacity = easeOut((age - 0.3) * 2);
          if (v.shock && v.shockMat) {
            const s = Math.min(1, Math.max(0, age / 1.6));
            v.shock.scale.setScalar(1 + s * 3.2);
            v.shockMat.uniforms.uOpacity!.value = (1 - s) * 0.8;
          }
        }
        for (const e of edges) {
          const age = (clock - e.to.node.ms) / 500;
          e.line.visible = age >= -0.2;
          e.mat.uniforms.uProgress!.value = easeOut(age + 0.2);
          const lit = selected && (e.to.node.id === selected || e.from.node.id === selected);
          e.mat.uniforms.uOpacity!.value = lit ? 0.95 : e.astra ? 0.7 : 0.28;
        }
      },
    };
  };
}
