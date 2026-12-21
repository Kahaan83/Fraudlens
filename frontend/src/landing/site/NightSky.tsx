import { useEffect, useRef } from "react";
import * as THREE from "three";

/* The night sky: a transaction network drawn as a field of accounts in 3D. One WebGL context for the
   whole public site, fixed behind every page. Clusters of accounts are linked by faint lines; one
   small ring near the centre is the flagged cycle (the shape case 222 was escalated for), and pulses
   run around it the way the agent walks the hops. Everything eases: camera, parallax, dimming and
   the per-page view all chase their targets with frame-rate independent damping. */

export type SkyView = "home" | "how" | "demo" | "trust" | "team" | "login" | "app";

type View = { cam: [number, number, number]; look: [number, number, number]; shift: number; dim: number };

const VIEWS: Record<SkyView, View> = {
  home: { cam: [0, 1.8, 11.5], look: [0, 0, 0], shift: 1.5, dim: 1.15 },
  how: { cam: [-4, 7, 15], look: [0, 0, 0], shift: 0, dim: 0.8 },
  demo: { cam: [5, -2, 16], look: [0, 0, 0], shift: 0, dim: 0.78 },
  trust: { cam: [0, 10, 12], look: [0, 0, 0], shift: 0, dim: 0.78 },
  team: { cam: [-6, 1, 14], look: [0, 0, 0], shift: 0, dim: 1 },
  login: { cam: [0, 0.8, 9.5], look: [0, 0, 0], shift: 0, dim: 1 },
  // Behind the analyst app: one still frame, set back and dimmed so tables read first.
  app: { cam: [3, 4, 15], look: [1.5, 0, 0], shift: 2.5, dim: 0.62 },
};

const BONE = new THREE.Color("#e9e4d8");
const EMBER = new THREE.Color("#f2a16a");

function rng(seed: number) {
  return () => {
    seed = (seed + 0x6d2b79f5) | 0;
    let t = Math.imul(seed ^ (seed >>> 15), 1 | seed);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

function gauss(r: () => number) {
  return Math.sqrt(-2 * Math.log(r() + 1e-9)) * Math.cos(2 * Math.PI * r());
}

/** Seeded, so every visit draws the same sky. */
function buildNetwork(small: boolean) {
  const r = rng(222);
  const clusters = small ? 22 : 38;
  const perCluster = small ? 26 : 40;
  const centres: THREE.Vector3[] = [];
  for (let c = 0; c < clusters; c++) {
    const a = r() * Math.PI * 2;
    const rad = 2.2 + Math.sqrt(r()) * 9;
    centres.push(new THREE.Vector3(Math.cos(a) * rad, gauss(r) * 1.4, Math.sin(a) * rad * 0.8));
  }
  const pos: THREE.Vector3[] = [];
  const cluster: number[] = [];
  centres.forEach((c, ci) => {
    const spread = 0.5 + r() * 0.9;
    for (let i = 0; i < perCluster; i++) {
      pos.push(new THREE.Vector3(c.x + gauss(r) * spread, c.y + gauss(r) * spread * 0.6, c.z + gauss(r) * spread));
      cluster.push(ci);
    }
  });
  // Dust: lone accounts between the clusters.
  const dust = small ? 260 : 520;
  for (let i = 0; i < dust; i++) {
    const a = r() * Math.PI * 2;
    const rad = Math.sqrt(r()) * 14;
    pos.push(new THREE.Vector3(Math.cos(a) * rad, gauss(r) * 2.2, Math.sin(a) * rad * 0.8));
    cluster.push(-1);
  }

  // Links: each clustered account to its two nearest neighbours in its cluster, plus bridges.
  const links: [number, number][] = [];
  const byCluster = new Map<number, number[]>();
  cluster.forEach((c, i) => c >= 0 && byCluster.set(c, [...(byCluster.get(c) ?? []), i]));
  for (const ids of byCluster.values()) {
    for (const i of ids) {
      const near = ids
        .filter((j) => j !== i)
        .map((j) => [j, pos[i].distanceToSquared(pos[j])] as const)
        .sort((a, b) => a[1] - b[1])
        .slice(0, 2);
      for (const [j] of near) if (i < j) links.push([i, j]);
    }
  }
  const cs = [...byCluster.values()];
  for (let b = 0; b < clusters * 1.6; b++) {
    const A = cs[Math.floor(r() * cs.length)];
    const B = cs[Math.floor(r() * cs.length)];
    if (A !== B) links.push([A[Math.floor(r() * A.length)], B[Math.floor(r() * B.length)]]);
  }

  // The flagged cycle: four accounts on a small tilted ring at the centre.
  const ring: number[] = [];
  for (let k = 0; k < 4; k++) {
    const a = (k / 4) * Math.PI * 2 + 0.4;
    pos.push(new THREE.Vector3(Math.cos(a) * 2.3, Math.sin(a) * 0.8, Math.sin(a) * 1.9));
    cluster.push(-2);
    ring.push(pos.length - 1);
  }
  // Feeders into the subject (ring[0]) from nearby clusters.
  const feeders: [number, number][] = [];
  for (let f = 0; f < 5; f++) {
    const ids = cs[Math.floor(r() * cs.length)];
    feeders.push([ids[Math.floor(r() * ids.length)], ring[f % 4]]);
  }
  return { pos, cluster, links, ring, feeders };
}

const POINT_VERT = /* glsl */ `
  attribute float aSize; attribute float aPhase; attribute vec3 aColor;
  uniform float uTime; uniform float uPixel; uniform float uDim; uniform float uMotion;
  varying vec3 vColor; varying float vAlpha;
  void main() {
    vec4 mv = modelViewMatrix * vec4(position, 1.0);
    float twinkle = 0.78 + 0.22 * sin(uTime * uMotion * (0.6 + aPhase) + aPhase * 40.0);
    float depth = smoothstep(32.0, 6.0, -mv.z);
    vColor = aColor;
    vAlpha = twinkle * mix(0.25, 1.0, depth) * uDim;
    gl_PointSize = min(aSize * uPixel * (30.0 / -mv.z), 64.0);
    gl_Position = projectionMatrix * mv;
  }
`;
const POINT_FRAG = /* glsl */ `
  varying vec3 vColor; varying float vAlpha;
  void main() {
    float d = length(gl_PointCoord - 0.5);
    float core = smoothstep(0.5, 0.0, d);
    float a = pow(core, 2.2) * vAlpha;
    if (a < 0.004) discard;
    gl_FragColor = vec4(vColor * a, a);
  }
`;
const LINE_VERT = /* glsl */ `
  attribute float aAlong; attribute float aSeed;
  uniform float uTime; uniform float uMotion;
  varying float vAlong; varying float vSeed; varying float vDepth;
  void main() {
    vec4 mv = modelViewMatrix * vec4(position, 1.0);
    vAlong = aAlong; vSeed = aSeed; vDepth = smoothstep(32.0, 6.0, -mv.z);
    gl_Position = projectionMatrix * mv;
  }
`;
const LINE_FRAG = /* glsl */ `
  uniform float uTime; uniform float uBase; uniform float uPulse; uniform float uSpeed; uniform vec3 uColor;
  uniform float uDim; uniform float uMotion; uniform float uGate;
  varying float vAlong; varying float vSeed; varying float vDepth;
  void main() {
    float cyc = uTime * uMotion * uSpeed + vSeed;
    float head = fract(cyc) * 1.4 - 0.2;
    float dist = vAlong - head;
    float trail = smoothstep(-0.35, 0.0, dist) * (1.0 - smoothstep(0.0, 0.03, dist));
    // Only some links carry a pulse on each lap, so the web flickers into life a few hops at a time.
    float gate = step(uGate, fract(sin(vSeed * 91.7 + floor(cyc) * 12.9) * 43758.5453));
    float a = (uBase + uPulse * trail * gate) * mix(0.3, 1.0, vDepth) * uDim;
    gl_FragColor = vec4(uColor * a, a);
  }
`;

function lineMaterial(color: THREE.Color, base: number, pulse: number, speed: number, gate: number) {
  return new THREE.ShaderMaterial({
    vertexShader: LINE_VERT,
    fragmentShader: LINE_FRAG,
    transparent: true,
    depthWrite: false,
    blending: THREE.AdditiveBlending,
    uniforms: {
      uTime: { value: 0 }, uBase: { value: base }, uPulse: { value: pulse }, uSpeed: { value: speed },
      uColor: { value: color }, uDim: { value: 1 }, uMotion: { value: 1 }, uGate: { value: gate },
    },
  });
}

function segments(pos: THREE.Vector3[], pairs: [number, number][], r: () => number) {
  const p = new Float32Array(pairs.length * 6);
  const along = new Float32Array(pairs.length * 2);
  const seed = new Float32Array(pairs.length * 2);
  pairs.forEach(([a, b], i) => {
    p.set([pos[a].x, pos[a].y, pos[a].z, pos[b].x, pos[b].y, pos[b].z], i * 6);
    along.set([0, 1], i * 2);
    const s = r();
    seed.set([s, s], i * 2);
  });
  const g = new THREE.BufferGeometry();
  g.setAttribute("position", new THREE.BufferAttribute(p, 3));
  g.setAttribute("aAlong", new THREE.BufferAttribute(along, 1));
  g.setAttribute("aSeed", new THREE.BufferAttribute(seed, 1));
  return g;
}

/** `still` draws one frame and never animates or listens to the pointer or scroll (the analyst app). */
export default function NightSky({ view, still = false }: { view: SkyView; still?: boolean }) {
  const host = useRef<HTMLDivElement>(null);
  const viewRef = useRef<SkyView>(view);
  const kick = useRef<() => void>(() => {});

  useEffect(() => {
    viewRef.current = view;
    kick.current();
  }, [view]);

  useEffect(() => {
    const el = host.current;
    if (!el) return;
    const reduced = still || window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    const small = window.innerWidth < 760;

    const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: false, powerPreference: "high-performance" });
    let ratio = Math.min(window.devicePixelRatio, 1.5);
    renderer.setPixelRatio(ratio);
    renderer.setClearColor(0x050506, 1);
    el.appendChild(renderer.domElement);

    const scene = new THREE.Scene();
    const camera = new THREE.PerspectiveCamera(48, 1, 0.1, 100);
    const world = new THREE.Group();
    const spin = new THREE.Group();
    world.add(spin);
    scene.add(world);

    const net = buildNetwork(small);
    const r = rng(7);

    // Accounts.
    const n = net.pos.length;
    const pp = new Float32Array(n * 3);
    const size = new Float32Array(n);
    const phase = new Float32Array(n);
    const col = new Float32Array(n * 3);
    const ringSet = new Set(net.ring);
    net.pos.forEach((v, i) => {
      pp.set([v.x, v.y, v.z], i * 3);
      const flagged = ringSet.has(i);
      size[i] = flagged ? (i === net.ring[0] ? 15 : 10) : net.cluster[i] === -1 ? 1.2 + r() * 1.4 : 1.8 + r() * 2.6;
      phase[i] = r();
      const c = flagged ? EMBER : BONE;
      col.set([c.r, c.g, c.b], i * 3);
    });
    const pg = new THREE.BufferGeometry();
    pg.setAttribute("position", new THREE.BufferAttribute(pp, 3));
    pg.setAttribute("aSize", new THREE.BufferAttribute(size, 1));
    pg.setAttribute("aPhase", new THREE.BufferAttribute(phase, 1));
    pg.setAttribute("aColor", new THREE.BufferAttribute(col, 3));
    const pointMat = new THREE.ShaderMaterial({
      vertexShader: POINT_VERT,
      fragmentShader: POINT_FRAG,
      transparent: true,
      depthWrite: false,
      blending: THREE.AdditiveBlending,
      uniforms: { uTime: { value: 0 }, uPixel: { value: renderer.getPixelRatio() }, uDim: { value: 1 }, uMotion: { value: 1 } },
    });
    spin.add(new THREE.Points(pg, pointMat));

    // Links: faint web, slow bone pulses wandering through it.
    const webMat = lineMaterial(BONE, 0.2, 1.1, 0.11, 0.62);
    spin.add(new THREE.LineSegments(segments(net.pos, net.links, r), webMat));

    // The flagged cycle and its feeders, in ember, pulses running around the ring.
    const ringPairs: [number, number][] = net.ring.map((a, k) => [a, net.ring[(k + 1) % net.ring.length]]);
    const ringMat = lineMaterial(EMBER, 0.32, 1.4, 0.3, 0);
    const ringGeo = segments(net.pos, ringPairs, () => 0);
    // Stagger the ring's pulses so one runs a lap: segment k starts a quarter later.
    const seeds = ringGeo.getAttribute("aSeed") as THREE.BufferAttribute;
    for (let k = 0; k < ringPairs.length; k++) {
      seeds.setX(k * 2, -k / 4);
      seeds.setX(k * 2 + 1, -k / 4);
    }
    spin.add(new THREE.LineSegments(ringGeo, ringMat));
    const feedMat = lineMaterial(EMBER, 0.1, 1.2, 0.16, 0.2);
    spin.add(new THREE.LineSegments(segments(net.pos, net.feeders, r), feedMat));

    // Money on the move: some bridges between clusters carry an ember pulse now and then.
    const flowPairs = net.links.filter((_, i) => i % 7 === 0);
    const flowMat = lineMaterial(EMBER, 0.0, 1.5, 0.07, 0.55);
    spin.add(new THREE.LineSegments(segments(net.pos, flowPairs, r), flowMat));

    const mats = [pointMat, webMat, ringMat, feedMat, flowMat];

    // State that chases targets.
    const cur = { ...VIEWS[viewRef.current], cam: [...VIEWS[viewRef.current].cam], look: [...VIEWS[viewRef.current].look] };
    const pointer = { x: 0, y: 0, tx: 0, ty: 0 };
    let scroll = 0;
    let scrollTarget = 0;
    let t = 0;
    let last = performance.now();
    let raf = 0;
    let running = true;

    function resize() {
      const w = el!.clientWidth;
      const h = el!.clientHeight;
      renderer.setSize(w, h, false);
      camera.aspect = w / h;
      camera.updateProjectionMatrix();
    }

    function frame(now: number, still = false) {
      const dt = Math.min(0.05, (now - last) / 1000);
      last = now;
      if (!reduced) t += dt;
      const target = VIEWS[viewRef.current];
      const narrow = el!.clientWidth < 900;
      const k = still ? 1 : 1 - Math.exp(-dt * 1.6);
      const kp = still ? 1 : 1 - Math.exp(-dt * 2.4);
      for (let i = 0; i < 3; i++) {
        cur.cam[i] += (target.cam[i] - cur.cam[i]) * k;
        cur.look[i] += (target.look[i] - cur.look[i]) * k;
      }
      cur.shift += ((narrow ? 0 : target.shift) - cur.shift) * k;
      cur.dim += ((narrow && viewRef.current === "home" ? 0.85 : target.dim) - cur.dim) * k;
      pointer.x += (pointer.tx - pointer.x) * kp;
      pointer.y += (pointer.ty - pointer.y) * kp;
      scroll += (scrollTarget - scroll) * (still ? 1 : 1 - Math.exp(-dt * 3));

      spin.rotation.y = t * 0.018;
      world.position.x = cur.shift;
      world.rotation.x = pointer.y * 0.09 + scroll * 0.18;
      world.rotation.y = pointer.x * 0.14;
      camera.position.set(cur.cam[0], cur.cam[1] - scroll * 1.4, cur.cam[2] + scroll * 2.2);
      camera.lookAt(cur.look[0], cur.look[1] - scroll * 0.8, cur.look[2]);
      for (const m of mats) {
        m.uniforms.uTime.value = t;
        m.uniforms.uDim.value = cur.dim;
        m.uniforms.uMotion.value = reduced ? 0 : 1;
      }
      renderer.render(scene, camera);
    }

    // Adaptive resolution: when frames run long for over a second (a weak GPU, a big screen, a busy
    // scroll), draw the sky at a lower pixel ratio, down to 0.75. The sky is soft points and faint
    // lines, so the change is hard to see, and the page's own scrolling keeps its frames.
    let avgMs = 16.7;
    let slowMs = 0;
    function adapt(ms: number) {
      avgMs += (Math.min(ms, 100) - avgMs) * 0.1;
      if (avgMs <= 24 || ratio <= 0.75) {
        slowMs = 0;
        return;
      }
      slowMs += ms;
      if (slowMs < 1200) return;
      ratio = Math.max(0.75, ratio - 0.25);
      renderer.setPixelRatio(ratio);
      pointMat.uniforms.uPixel.value = ratio;
      resize();
      slowMs = 0;
      avgMs = 16.7;
    }

    function loop(now: number) {
      adapt(now - last);
      frame(now);
      if (running) raf = requestAnimationFrame(loop);
    }

    function onPointer(e: PointerEvent) {
      pointer.tx = (e.clientX / window.innerWidth) * 2 - 1;
      pointer.ty = (e.clientY / window.innerHeight) * 2 - 1;
    }
    function onScroll() {
      scrollTarget = Math.min(1, window.scrollY / Math.max(1, window.innerHeight));
      if (reduced) frame(performance.now(), true);
    }
    function onVisible() {
      cancelAnimationFrame(raf);
      running = !document.hidden && !reduced;
      last = performance.now();
      if (running) raf = requestAnimationFrame(loop);
    }

    resize();
    onScroll();
    frame(performance.now(), true);
    kick.current = () => {
      if (reduced) frame(performance.now(), true);
    };
    const ro = new ResizeObserver(() => {
      resize();
      frame(performance.now(), reduced);
    });
    ro.observe(el);
    if (!reduced) {
      window.addEventListener("pointermove", onPointer, { passive: true });
      raf = requestAnimationFrame(loop);
    }
    if (!still) window.addEventListener("scroll", onScroll, { passive: true });
    document.addEventListener("visibilitychange", onVisible);
    requestAnimationFrame(() => el.classList.add("is-lit"));

    return () => {
      running = false;
      cancelAnimationFrame(raf);
      ro.disconnect();
      window.removeEventListener("pointermove", onPointer);
      window.removeEventListener("scroll", onScroll);
      document.removeEventListener("visibilitychange", onVisible);
      scene.traverse((o) => {
        const m = o as THREE.Mesh;
        m.geometry?.dispose();
      });
      mats.forEach((m) => m.dispose());
      renderer.dispose();
      // Give the context back now: each sign-in and sign-out remounts the scene.
      renderer.forceContextLoss();
      renderer.domElement.remove();
    };
  }, [still]);

  return <div ref={host} className="sky" aria-hidden="true" />;
}
