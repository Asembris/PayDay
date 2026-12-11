import * as THREE from "three";
import { band, engravingMaterial, ring, type EngravingMaterial } from "./guilloche";
import type { StageContext, StageScene } from "./stage";

export interface RosetteBand {
  key: string;
  /** Share of the indicative value, 0..1. Geometry only; never displayed as a figure. */
  weight: number;
  color: string;
}

/** Written by the scene, called by the page: focus a holding, or find what lies under the pointer. */
export interface SealController {
  setFocus?: (key: string | null) => void;
  /** x, y in 0..1 of the stage box; returns the holding key under that point, if any. */
  pick?: (x: number, y: number) => string | null;
}

const easeOutExpo = (x: number) => (x >= 1 ? 1 : 1 - Math.pow(2, -10 * x));
const clamp01 = (x: number) => Math.min(1, Math.max(0, x));

const FOV = 30;
const DISTANCE = 6.6;
const COLLAR = { ticksIn: 1.66, ticksOut: 1.71, major: 1.745, arc: 1.79, frame: 1.9 };

function arcGeometry(radius: number, from: number, to: number, samples = 160): THREE.BufferGeometry {
  // Angles run clockwise from twelve o'clock, like a dial.
  const n = Math.max(2, Math.ceil(samples * Math.abs(to - from)));
  const positions = new Float32Array((n + 1) * 3);
  const along = new Float32Array(n + 1);
  for (let i = 0; i <= n; i++) {
    const a = Math.PI / 2 - (from + (to - from) * (i / n)) * Math.PI * 2;
    positions[i * 3] = radius * Math.cos(a);
    positions[i * 3 + 1] = radius * Math.sin(a);
    positions[i * 3 + 2] = 0;
    along[i] = i / n;
  }
  const g = new THREE.BufferGeometry();
  g.setAttribute("position", new THREE.BufferAttribute(positions, 3));
  g.setAttribute("along", new THREE.BufferAttribute(along, 1));
  return g;
}

function ticksGeometry(count: number): THREE.BufferGeometry {
  // One hundred graduations, every tenth cut deeper: the dial the value collar is read against.
  const positions: number[] = [];
  const along: number[] = [];
  for (let i = 0; i < count; i++) {
    const a = Math.PI / 2 - (i / count) * Math.PI * 2;
    const outer = i % 10 === 0 ? COLLAR.major : COLLAR.ticksOut;
    positions.push(COLLAR.ticksIn * Math.cos(a), COLLAR.ticksIn * Math.sin(a), 0, outer * Math.cos(a), outer * Math.sin(a), 0);
    along.push(i / count, i / count);
  }
  const g = new THREE.BufferGeometry();
  g.setAttribute("position", new THREE.Float32BufferAttribute(positions, 3));
  g.setAttribute("along", new THREE.Float32BufferAttribute(along, 1));
  return g;
}

/**
 * The treasury's signature. Each holding is one woven band whose relief and lobe swing scale with
 * its share of indicative value; a graduated collar around the rim states those shares as arcs.
 */
export function rosetteScene(bands: RosetteBand[], pointer: { x: number; y: number }, control: SealController = {}) {
  return ({ scene, width, height }: StageContext): StageScene => {
    const camera = new THREE.PerspectiveCamera(FOV, width / height, 0.1, 50);
    camera.position.set(0, 0, DISTANCE);
    const seal = new THREE.Group();
    scene.add(seal);

    interface Part {
      key: string | null;
      materials: EngravingMaterial[];
      base: number[];
      delay: number;
      duration: number;
      focus: number;
    }
    const parts: Part[] = [];
    const groups: THREE.Group[] = [];
    const radii: { key: string; r: number }[] = [];
    const add = (key: string | null, materials: EngravingMaterial[], delay: number, duration = 1.4) =>
      parts.push({ key, materials, base: materials.map((m) => m.uniforms.uOpacity!.value as number), delay, duration, focus: 1 });

    const n = Math.max(1, bands.length);
    bands.forEach((b, i) => {
      const radius = 0.8 + (i / Math.max(1, n - 1)) * 0.66;
      const share = Math.sqrt(clamp01(b.weight));
      const lobes = [11, 17, 23, 31, 37, 43][i % 6]!;
      const { group, materials } = band(
        {
          radius,
          amplitude: 0.03 + share * 0.085,
          lobes,
          harmonic: lobes * 2 + 1,
          harmonicAmplitude: 0.008 + share * 0.025,
          relief: 0.03 + share * 0.16,
        },
        8 + Math.round(share * 16),
        b.color,
        0.34 + share * 0.42,
      );
      seal.add(group);
      groups.push(group);
      radii.push({ key: b.key, r: radius });
      add(b.key, materials, 0.15 + i * 0.16);
    });

    // The collar: graduations, then one engraved arc per holding sized by its share of value.
    const tickMat = engravingMaterial("#1a2a33", 0.4);
    seal.add(new THREE.LineSegments(ticksGeometry(100), tickMat));
    add(null, [tickMat], 0.35, 1.2);

    const total = bands.reduce((a, b) => a + Math.max(0, b.weight), 0) || 1;
    const arcs: { key: string; from: number; to: number }[] = [];
    let cursor = 0;
    bands.forEach((b, i) => {
      const span = Math.max(0, b.weight) / total;
      if (span <= 0) return;
      const gap = Math.min(0.004, span / 4);
      const from = cursor + gap;
      const to = cursor + span - gap;
      cursor += span;
      arcs.push({ key: b.key, from, to });
      const m = engravingMaterial(b.color, 0.95);
      const inner = engravingMaterial(b.color, 0.45);
      seal.add(new THREE.Line(arcGeometry(COLLAR.arc, from, to), m));
      seal.add(new THREE.Line(arcGeometry(COLLAR.arc - 0.022, from, to), inner));
      add(b.key, [m, inner], 0.8 + i * 0.12, 0.9);
    });

    const frameMat = engravingMaterial("#1a2a33", 0.5);
    seal.add(ring({ radius: COLLAR.frame, amplitude: 0.008, lobes: 160 }, frameMat));
    const frameInner = engravingMaterial("#a8863a", 0.55);
    seal.add(ring({ radius: COLLAR.ticksIn - 0.035, amplitude: 0, lobes: 1, samples: 360 }, frameInner));
    add(null, [frameMat, frameInner], 0.5, 1.6);

    let focusKey: string | null = null;
    control.setFocus = (key) => {
      focusKey = key;
    };
    control.pick = (x, y) => {
      // Project the pointer onto the seal's plane; the seal's tilt is small enough to ignore here.
      const half = Math.tan((FOV / 2) * (Math.PI / 180)) * camera.position.z;
      const wx = (x - 0.5) * 2 * half * camera.aspect;
      const wy = (0.5 - y) * 2 * half;
      const r = Math.hypot(wx, wy);
      if (r > COLLAR.ticksIn - 0.06 && r < COLLAR.frame + 0.08) {
        let turn = (Math.PI / 2 - Math.atan2(wy, wx)) / (Math.PI * 2);
        turn = ((turn % 1) + 1) % 1;
        return arcs.find((a) => turn >= a.from - 0.004 && turn <= a.to + 0.004)?.key ?? null;
      }
      let best: { key: string; d: number } | null = null;
      for (const b of radii) {
        const d = Math.abs(r - b.r);
        if (d < 0.14 && (!best || d < best.d)) best = { key: b.key, d };
      }
      return best?.key ?? null;
    };

    let rx = 0;
    let ry = 0;
    let vx = 0;
    let vy = 0;
    const resize = (w: number, h: number) => {
      camera.aspect = w / h;
      camera.position.z = w / h < 1 ? (DISTANCE / (w / h)) * 0.98 : DISTANCE;
      camera.updateProjectionMatrix();
    };
    return {
      camera,
      resize,
      update(t, dt) {
        for (const p of parts) {
          const k = easeOutExpo(clamp01((t - p.delay) / p.duration));
          // Focus: the chosen holding brightens, the others recede to a faint ghost of the weave.
          const target = !focusKey || !p.key ? (focusKey && !p.key ? 0.55 : 1) : p.key === focusKey ? 1.5 : 0.16;
          p.focus += (target - p.focus) * Math.min(1, dt * 9);
          p.materials.forEach((m, i) => {
            m.uniforms.uProgress!.value = k;
            m.uniforms.uHead!.value = 1 - k;
            m.uniforms.uOpacity!.value = Math.min(1, p.base[i]! * p.focus);
          });
        }
        groups.forEach((g, i) => (g.rotation.z = t * (i % 2 ? 0.03 : -0.022) * (1 + i * 0.18)));
        // Pointer tilt through a critically damped spring so the seal feels like a held coin.
        const k = 38;
        const d = 2 * Math.sqrt(k);
        vx += (pointer.y * 0.26 - rx) * k * dt - vx * d * dt;
        vy += (pointer.x * 0.34 - ry) * k * dt - vy * d * dt;
        rx += vx * dt;
        ry += vy * dt;
        seal.rotation.x = rx;
        seal.rotation.y = ry;
      },
    };
  };
}
