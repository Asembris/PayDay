import * as THREE from "three";
import { band, engravingMaterial, INK, ring, type EngravingMaterial } from "./guilloche";
import type { StageContext, StageScene } from "./stage";

// A four-second cut of the seal: a single burin point, rings engraved outward in staggered passes,
// a camera that rises from a raking angle to face the medallion, and a gold lathe sweep that
// lands as the wordmark appears.

const easeInOutSine = (x: number) => -(Math.cos(Math.PI * x) - 1) / 2;
const easeOutExpo = (x: number) => (x >= 1 ? 1 : 1 - Math.pow(2, -10 * x));
const clamp01 = (x: number) => Math.min(1, Math.max(0, x));
const seg = (t: number, a: number, b: number) => clamp01((t - a) / (b - a));

export function introScene({ scene, width, height }: StageContext): StageScene {
  const camera = new THREE.PerspectiveCamera(35, width / height, 0.1, 100);
  const seal = new THREE.Group();
  scene.add(seal);

  type Pass = { materials: EngravingMaterial[]; start: number; length: number };
  const passes: Pass[] = [];
  const add = (group: THREE.Object3D, materials: EngravingMaterial[], start: number, length: number) => {
    seal.add(group);
    passes.push({ materials, start, length });
  };

  // Inner rosette: dense interlace in paper white.
  const inner = band({ radius: 0.42, amplitude: 0.16, lobes: 9, relief: 0.05 }, 18, INK.paper, 0.32, true);
  add(inner.group, inner.materials, 0.0, 0.95);
  // Middle bands: plate green, two counter-phased weaves.
  const midA = band({ radius: 0.95, amplitude: 0.1, lobes: 24, harmonic: 6, harmonicAmplitude: 0.05, relief: 0.08 }, 14, "#7fb7a4", 0.28, true);
  add(midA.group, midA.materials, 0.25, 1.1);
  const midB = band({ radius: 1.18, amplitude: 0.06, lobes: 36, phase: 0.4, relief: 0.04 }, 10, INK.paper, 0.22, true);
  add(midB.group, midB.materials, 0.5, 1.0);
  // Outer border: foil gold, the security edge.
  const outer = band({ radius: 1.55, amplitude: 0.035, lobes: 72, harmonic: 8, harmonicAmplitude: 0.05 }, 6, "#d8b866", 0.42, true);
  add(outer.group, outer.materials, 0.75, 1.05);
  const rimMat = engravingMaterial("#d8b866", 0.7, true);
  add(ring({ radius: 1.72, amplitude: 0, lobes: 1 }, rimMat), [rimMat], 0.95, 0.85);
  const rimMat2 = engravingMaterial(INK.paper, 0.35, true);
  add(ring({ radius: 1.78, amplitude: 0.008, lobes: 180 }, rimMat2), [rimMat2], 1.1, 0.85);

  // Burin filings: dust caught in the rake light.
  const dustCount = 700;
  const dustPos = new Float32Array(dustCount * 3);
  let seed = 7;
  const rnd = () => ((seed = (seed * 16807) % 2147483647) - 1) / 2147483646;
  for (let i = 0; i < dustCount; i++) {
    const a = rnd() * Math.PI * 2;
    const r = 0.3 + Math.pow(rnd(), 0.6) * 3.2;
    dustPos[i * 3] = Math.cos(a) * r;
    dustPos[i * 3 + 1] = Math.sin(a) * r;
    dustPos[i * 3 + 2] = (rnd() - 0.5) * 2.4;
  }
  const dustGeo = new THREE.BufferGeometry();
  dustGeo.setAttribute("position", new THREE.BufferAttribute(dustPos, 3));
  const dustMat = new THREE.PointsMaterial({
    color: "#cfd9d2",
    size: 0.016,
    transparent: true,
    opacity: 0,
    depthWrite: false,
    blending: THREE.AdditiveBlending,
  });
  const dust = new THREE.Points(dustGeo, dustMat);
  scene.add(dust);

  // Lathe sweep: a thin gold arc that travels once around the border.
  const sweepMat = engravingMaterial("#f3dc9a", 0, true);
  const sweep = new THREE.Line(
    new THREE.BufferGeometry().setFromPoints(
      Array.from({ length: 64 }, (_, i) => {
        const a = (i / 63) * 0.9;
        return new THREE.Vector3(Math.cos(a) * 1.64, Math.sin(a) * 1.64, 0.02);
      }),
    ),
    sweepMat,
  );
  sweep.geometry.setAttribute("along", new THREE.BufferAttribute(new Float32Array(64).fill(0), 1));
  seal.add(sweep);

  const resize = (w: number, h: number) => {
    camera.aspect = w / h;
    // Keep the medallion at roughly half the frame height on any aspect, including portrait.
    const fit = w / h < 1 ? 1.35 / (w / h) : 1;
    camera.userData.fit = fit;
    camera.updateProjectionMatrix();
  };
  resize(width, height);

  return {
    camera,
    resize,
    update(t) {
      for (const p of passes) {
        const k = easeOutExpo(seg(t, p.start, p.start + p.length));
        for (const m of p.materials) {
          m.uniforms.uProgress!.value = k;
          m.uniforms.uHead!.value = 1 - seg(t, p.start + p.length * 0.7, p.start + p.length);
        }
      }
      // Camera: raking angle → face-on, push-in with a ~70° orbit, then settle.
      const c = easeInOutSine(seg(t, 0, 3.4));
      const fit = (camera.userData.fit as number) ?? 1;
      const dist = (9.6 - 2.6 * c) * fit;
      const tilt = (1 - c) * 1.05;
      const orbit = -0.6 + c * 0.6;
      camera.position.set(Math.sin(orbit) * dist * Math.cos(tilt), -Math.sin(tilt) * dist, Math.cos(orbit) * dist * Math.cos(tilt));
      camera.lookAt(0, 0, 0);
      inner.group.rotation.z = -t * 0.22;
      midA.group.rotation.z = t * 0.08;
      outer.group.rotation.z = -t * 0.03;
      dust.rotation.z = t * 0.04;
      dustMat.opacity = 0.8 * seg(t, 0.0, 0.35) * (1 - 0.6 * seg(t, 3.0, 3.9));
      // Lathe sweep across the border between 2.0 s and 3.0 s.
      const s = seg(t, 2.0, 3.0);
      sweep.rotation.z = s * Math.PI * 2;
      sweepMat.uniforms.uOpacity!.value = Math.sin(s * Math.PI) * 0.9;
      // Final settle: the seal recedes slightly as the title lands.
      const settle = easeInOutSine(seg(t, 2.9, 4.0));
      seal.scale.setScalar(1 - settle * 0.16);
      seal.position.y = settle * 0.6;
    },
  };
}
