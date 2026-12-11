import * as THREE from "three";
import { band, engravingMaterial, ring, type EngravingMaterial } from "./guilloche";
import type { StageContext, StageScene } from "./stage";

export interface RosetteBand {
  key: string;
  /** Share of the indicative value, 0..1. Geometry only; never displayed as a figure. */
  weight: number;
  color: string;
}

const easeOutExpo = (x: number) => (x >= 1 ? 1 : 1 - Math.pow(2, -10 * x));

/**
 * The treasury's signature. Each holding is one woven band; its depth of relief and lobe swing
 * scale with its share of indicative value, so a different treasury engraves a different seal.
 */
export function rosetteScene(bands: RosetteBand[], pointer: { x: number; y: number }) {
  return ({ scene, width, height }: StageContext): StageScene => {
    const camera = new THREE.PerspectiveCamera(32, width / height, 0.1, 50);
    camera.position.set(0, 0, 6.4);
    const seal = new THREE.Group();
    scene.add(seal);
    const all: { materials: EngravingMaterial[]; delay: number }[] = [];
    const groups: THREE.Group[] = [];

    const n = Math.max(1, bands.length);
    bands.forEach((b, i) => {
      const inner = 0.38 + (i / n) * 1.25;
      const share = Math.sqrt(Math.max(0, Math.min(1, b.weight)));
      const lobes = [7, 13, 19, 29, 37, 43][i % 6]!;
      const { group, materials } = band(
        {
          radius: inner + 0.12,
          amplitude: 0.025 + share * 0.17,
          lobes,
          harmonic: lobes * 2 + 1,
          harmonicAmplitude: 0.01 + share * 0.04,
          relief: 0.04 + share * 0.18,
        },
        8 + Math.round(share * 16),
        b.color,
        0.36 + share * 0.4,
      );
      seal.add(group);
      groups.push(group);
      all.push({ materials, delay: i * 0.16 });
    });
    const frameMat = engravingMaterial("#1a2a33", 0.55);
    seal.add(ring({ radius: 1.86, amplitude: 0.01, lobes: 144 }, frameMat));
    all.push({ materials: [frameMat], delay: 0.5 });

    let rx = 0;
    let ry = 0;
    let vx = 0;
    let vy = 0;
    const resize = (w: number, h: number) => {
      camera.aspect = w / h;
      camera.position.z = w / h < 0.9 ? 6.4 / (w / h) * 0.9 : 6.4;
      camera.updateProjectionMatrix();
    };
    return {
      camera,
      resize,
      update(t, dt) {
        for (const a of all) {
          const k = easeOutExpo(Math.min(1, Math.max(0, (t - a.delay) / 1.4)));
          for (const m of a.materials) {
            m.uniforms.uProgress!.value = k;
            m.uniforms.uHead!.value = 1 - k;
          }
        }
        groups.forEach((g, i) => (g.rotation.z = t * (i % 2 ? 0.035 : -0.025) * (1 + i * 0.2)));
        // Pointer tilt through a critically damped spring so the seal feels like a held coin.
        const k = 38;
        const d = 2 * Math.sqrt(k);
        vx += (pointer.y * 0.32 - rx) * k * dt - vx * d * dt;
        vy += (pointer.x * 0.42 - ry) * k * dt - vy * d * dt;
        rx += vx * dt;
        ry += vy * dt;
        seal.rotation.x = rx;
        seal.rotation.y = ry;
      },
    };
  };
}
