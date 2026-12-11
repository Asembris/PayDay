import * as THREE from "three";
import { band, engravingMaterial, ring, type EngravingMaterial } from "./guilloche";
import type { StageContext, StageScene } from "./stage";

export interface FlowNode {
  id: string;
  /** Normalised position inside the stage, 0..1. */
  x: number;
  y: number;
  /** Radius in CSS pixels. */
  r: number;
  color: string;
  lobes?: number;
}

export type FlowKind = "existing" | "swap" | "payment" | "change" | "rejected" | "fee";

export interface FlowLink {
  id: string;
  from: string;
  to: string;
  /** Engraved strand count: the visual weight of the quantity. */
  strands: number;
  kind: FlowKind;
}

export interface FlowSpec {
  nodes: FlowNode[];
  links: FlowLink[];
}

const KIND_COLOR: Record<FlowKind, string> = {
  existing: "#1a2a33",
  swap: "#2e6b5b",
  payment: "#2a6a86",
  change: "#7b5b3c",
  rejected: "#a83a2c",
  fee: "#7b5b3c",
};

export interface FlowController {
  setFocus(id: string | null): void;
}

/** A settlement drawn as engraving: links are hatched strands, value moves as particles. */
export function flowScene(spec: FlowSpec, controller: Partial<FlowController>) {
  return ({ scene, width, height, reduced }: StageContext): StageScene => {
    const camera = new THREE.OrthographicCamera(0, width, 0, -height, -100, 100);
    let w = width;
    let h = height;
    let focus: string | null = null;
    const pos = (n: FlowNode) => new THREE.Vector3(n.x * w, -n.y * h, 0);
    const nodes = new Map(spec.nodes.map((n) => [n.id, n]));

    type NodeView = { node: FlowNode; group: THREE.Group; materials: EngravingMaterial[] };
    const nodeViews: NodeView[] = spec.nodes.map((node, i) => {
      const group = new THREE.Group();
      const lobes = node.lobes ?? [9, 13, 17, 21, 7][i % 5]!;
      const b = band({ radius: node.r * 0.72, amplitude: node.r * 0.2, lobes, harmonic: lobes * 2 + 1, relief: node.r * 0.3, samples: 220 }, 10, node.color, 0.75);
      group.add(b.group);
      const rimMat = engravingMaterial(node.color, 0.5);
      group.add(ring({ radius: node.r, amplitude: 0.4, lobes: 60, samples: 240 }, rimMat));
      scene.add(group);
      return { node, group, materials: [...b.materials, rimMat] };
    });

    type LinkView = {
      link: FlowLink;
      strands: { line: THREE.Line; mat: EngravingMaterial }[];
      curve: THREE.CubicBezierCurve3 | null;
      cross?: THREE.LineSegments;
    };
    const linkViews: LinkView[] = spec.links.map((link) => {
      const color = KIND_COLOR[link.kind];
      const strands = Array.from({ length: Math.max(1, link.strands) }, () => {
        const mat = engravingMaterial(color, link.kind === "rejected" ? 0.55 : 0.42);
        const line = new THREE.Line(new THREE.BufferGeometry(), mat);
        scene.add(line);
        return { line, mat };
      });
      const view: LinkView = { link, strands, curve: null };
      if (link.kind === "rejected") {
        view.cross = new THREE.LineSegments(
          new THREE.BufferGeometry(),
          new THREE.LineBasicMaterial({ color: "#a83a2c", transparent: true, opacity: 0.95 }),
        );
        scene.add(view.cross);
      }
      return view;
    });

    // Particles carry value along every non-rejected link.
    const carriers = linkViews.filter((l) => l.link.kind !== "rejected");
    const perLink = carriers.map((l) => Math.min(40, 4 + l.link.strands * 3));
    const total = perLink.reduce((a, b) => a + b, 0);
    const pPos = new Float32Array(total * 3);
    const pCol = new Float32Array(total * 3);
    const pSeed = new Float32Array(total);
    let k = 0;
    carriers.forEach((l, li) => {
      const c = new THREE.Color(KIND_COLOR[l.link.kind]);
      for (let i = 0; i < perLink[li]!; i++, k++) {
        pCol.set([c.r, c.g, c.b], k * 3);
        pSeed[k] = (i / perLink[li]!) + ((i * 7919) % 13) / 130;
      }
    });
    const pGeo = new THREE.BufferGeometry();
    pGeo.setAttribute("position", new THREE.BufferAttribute(pPos, 3));
    pGeo.setAttribute("color", new THREE.BufferAttribute(pCol, 3));
    const pMat = new THREE.PointsMaterial({ size: 3.2, vertexColors: true, transparent: true, opacity: 0.9, depthWrite: false, sizeAttenuation: false });
    const particles = new THREE.Points(pGeo, pMat);
    scene.add(particles);

    const layout = () => {
      for (const v of nodeViews) v.group.position.copy(pos(v.node));
      for (const v of linkViews) {
        const a = nodes.get(v.link.from);
        const b = nodes.get(v.link.to);
        if (!a || !b) continue;
        const pa = pos(a).add(new THREE.Vector3(a.r, 0, 0));
        const pb = pos(b).sub(new THREE.Vector3(b.r, 0, 0));
        const dx = (pb.x - pa.x) * 0.5;
        v.curve = new THREE.CubicBezierCurve3(pa, pa.clone().add(new THREE.Vector3(dx, 0, 0)), pb.clone().sub(new THREE.Vector3(dx, 0, 0)), pb);
        const n = v.strands.length;
        v.strands.forEach((s, i) => {
          const off = (i - (n - 1) / 2) * 2.2;
          const pts = v.curve!.getPoints(80).map((p, j, arr) => {
            // Strands converge at both ends, like hatching gathered by the burin.
            const taper = Math.sin((j / (arr.length - 1)) * Math.PI);
            return new THREE.Vector3(p.x, p.y + off * (0.25 + 0.75 * taper), -1);
          });
          s.line.geometry.dispose();
          s.line.geometry = new THREE.BufferGeometry().setFromPoints(pts);
          s.line.geometry.setAttribute("along", new THREE.BufferAttribute(Float32Array.from(pts, (_, j) => j / 80), 1));
        });
        if (v.cross) {
          const m = v.curve.getPoint(0.5);
          const s = 9;
          v.cross.geometry.dispose();
          v.cross.geometry = new THREE.BufferGeometry().setFromPoints([
            new THREE.Vector3(m.x - s, m.y - s, 2),
            new THREE.Vector3(m.x + s, m.y + s, 2),
            new THREE.Vector3(m.x - s, m.y + s, 2),
            new THREE.Vector3(m.x + s, m.y - s, 2),
          ]);
        }
      }
    };
    layout();
    controller.setFocus = (id) => (focus = id);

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
        const draw = reduced ? 1 : Math.min(1, t / 1.3);
        const e = 1 - Math.pow(1 - draw, 3);
        for (const v of nodeViews) {
          for (const m of v.materials) {
            m.uniforms.uProgress!.value = e;
            m.uniforms.uHead!.value = 1 - e;
          }
          v.group.rotation.z = (reduced ? 0 : t) * 0.12 * (v.node.x < 0.5 ? 1 : -1);
          v.group.rotation.y = reduced ? 0 : Math.sin(t * 0.5 + v.node.y * 6) * 0.35;
        }
        for (const v of linkViews) {
          const dim = focus && focus !== v.link.id && focus !== v.link.from && focus !== v.link.to;
          for (const s of v.strands) {
            s.mat.uniforms.uProgress!.value = Math.min(1, Math.max(0, (draw - 0.25) / 0.75));
            s.mat.uniforms.uOpacity!.value = dim ? 0.1 : v.link.kind === "rejected" ? 0.55 : 0.42;
          }
        }
        let i = 0;
        carriers.forEach((l, li) => {
          const speed = l.link.kind === "payment" ? 0.16 : 0.12;
          const dim = focus && focus !== l.link.id && focus !== l.link.from && focus !== l.link.to;
          for (let j = 0; j < perLink[li]!; j++, i++) {
            const u = ((reduced ? 0 : t * speed) + pSeed[i]!) % 1;
            const p = l.curve ? l.curve.getPoint(u) : new THREE.Vector3();
            const lane = ((j % l.link.strands) - (l.link.strands - 1) / 2) * 2.2 * Math.sin(u * Math.PI);
            const visible = draw >= 1 && !dim;
            pPos[i * 3] = p.x;
            pPos[i * 3 + 1] = p.y + lane;
            pPos[i * 3 + 2] = visible ? 1 : -500;
          }
        });
        pGeo.attributes.position!.needsUpdate = true;
      },
    };
  };
}
