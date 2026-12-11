import * as THREE from "three";

// Guilloché: the interlaced engraved rosettes of banknotes and bond certificates, the oldest
// visual vocabulary for "this instrument is genuine". Every ring is a closed parametric curve
// r(θ) = R + A·sin(kθ + φ) + B·sin(jθ − φ), drawn as a 1-device-pixel line like an intaglio cut.

export interface RingSpec {
  radius: number;
  amplitude: number;
  lobes: number;
  harmonic?: number;
  harmonicAmplitude?: number;
  phase?: number;
  samples?: number;
  /** Vertical relief, so a seal reads as engraved metal when the camera tilts. */
  relief?: number;
}

export function ringGeometry(spec: RingSpec): THREE.BufferGeometry {
  const n = spec.samples ?? 720;
  const positions = new Float32Array((n + 1) * 3);
  const along = new Float32Array(n + 1);
  const phase = spec.phase ?? 0;
  const j = spec.harmonic ?? spec.lobes * 3;
  const b = spec.harmonicAmplitude ?? spec.amplitude * 0.18;
  const relief = spec.relief ?? 0;
  for (let i = 0; i <= n; i++) {
    const th = (i / n) * Math.PI * 2;
    const r = spec.radius + spec.amplitude * Math.sin(spec.lobes * th + phase) + b * Math.sin(j * th - phase);
    positions[i * 3] = r * Math.cos(th);
    positions[i * 3 + 1] = r * Math.sin(th);
    positions[i * 3 + 2] = relief * Math.sin(spec.lobes * th + phase);
    along[i] = i / n;
  }
  const geometry = new THREE.BufferGeometry();
  geometry.setAttribute("position", new THREE.BufferAttribute(positions, 3));
  geometry.setAttribute("along", new THREE.BufferAttribute(along, 1));
  return geometry;
}

const vertex = /* glsl */ `
  attribute float along;
  varying float vAlong;
  varying float vDepth;
  void main() {
    vAlong = along;
    vec4 mv = modelViewMatrix * vec4(position, 1.0);
    vDepth = -mv.z;
    gl_Position = projectionMatrix * mv;
  }
`;

const fragment = /* glsl */ `
  uniform vec3 uColor;
  uniform float uOpacity;
  uniform float uProgress;
  uniform float uHead;
  uniform float uFog;
  varying float vAlong;
  varying float vDepth;
  void main() {
    if (vAlong > uProgress) discard;
    // The burin's leading edge burns brighter while a line is being cut.
    float head = uHead * smoothstep(uProgress - 0.06, uProgress, vAlong) * step(uProgress, 0.999);
    float fog = mix(1.0, clamp(1.6 - vDepth * 0.12, 0.25, 1.0), uFog);
    gl_FragColor = vec4(uColor * (1.0 + head * 1.6), uOpacity * fog * (1.0 + head));
  }
`;

export function engravingMaterial(color: THREE.ColorRepresentation, opacity = 1, additive = false) {
  return new THREE.ShaderMaterial({
    uniforms: {
      uColor: { value: new THREE.Color(color) },
      uOpacity: { value: opacity },
      uProgress: { value: 1 },
      uHead: { value: 0 },
      uFog: { value: 0 },
    },
    vertexShader: vertex,
    fragmentShader: fragment,
    transparent: true,
    depthWrite: false,
    blending: additive ? THREE.AdditiveBlending : THREE.NormalBlending,
  });
}

export type EngravingMaterial = ReturnType<typeof engravingMaterial>;

export function ring(spec: RingSpec, material: EngravingMaterial): THREE.Line {
  return new THREE.Line(ringGeometry(spec), material);
}

/** A family of phase-shifted rings: the woven band that makes a rosette. */
export function band(
  spec: RingSpec,
  copies: number,
  color: THREE.ColorRepresentation,
  opacity: number,
  additive = false,
): { group: THREE.Group; materials: EngravingMaterial[] } {
  const group = new THREE.Group();
  const materials: EngravingMaterial[] = [];
  for (let c = 0; c < copies; c++) {
    const m = engravingMaterial(color, opacity, additive);
    materials.push(m);
    // Copies spread across a full phase turn so their crests cross: the interlace of a guilloché weave.
    group.add(ring({ ...spec, phase: (spec.phase ?? 0) + (c / copies) * Math.PI * 2 }, m));
  }
  return { group, materials };
}

export const INK = {
  paper: "#e3e7e0",
  paperDeep: "#d3dad1",
  ink: "#1a2a33",
  plate: "#2e6b5b",
  foil: "#a8863a",
  cancel: "#a83a2c",
  sim: "#2a6a86",
  sepia: "#7b5b3c",
};
