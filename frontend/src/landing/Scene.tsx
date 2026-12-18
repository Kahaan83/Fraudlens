import { Canvas, useFrame } from "@react-three/fiber";
import { useEffect, useLayoutEffect, useMemo, useRef, useState, type RefObject } from "react";
import * as THREE from "three";

import { cameraAt, smooth, stepWindows } from "./render3d";
import { STORY } from "./story";

/* The live scene: flat, unlit, matte, thin ink lines on the page's --bg (the canvas is transparent,
   so the stage's own background shows through and follows data-theme). No lights, no post-processing.
   World units: the accounts lie on the XY plane; the camera looks down at it from -y and +z. */

type Tokens = {
  paper: string; ink: string; mute: string; line: string; red: string;
  teal: string; tealInk: string; tealMute: string; bg: string; guilloche: string; tealOnPaper: string;
};

function readTokens(): Tokens {
  const css = getComputedStyle(document.documentElement);
  const v = (name: string) => css.getPropertyValue(name).trim() || "#000";
  const dark = document.documentElement.dataset.theme === "dark";
  return {
    bg: v("--bg"), paper: v("--paper"), ink: v("--ink"), mute: v("--mute"), line: v("--line"), red: v("--red"),
    teal: v("--teal"), tealInk: v("--teal-ink"), tealMute: v("--teal-mute"),
    // tokens.css draws the guilloche in --teal on light and in the dark --teal-mark on dark; the same
    // pair keeps the source markers readable on paper in both themes.
    guilloche: dark ? v("--teal-mark") : v("--teal"),
    tealOnPaper: dark ? v("--teal-mark") : v("--teal"),
  };
}

/** The palette, read at mount and again whenever the app flips data-theme. */
function useTokens(): Tokens {
  const [tokens, setTokens] = useState(readTokens);
  useEffect(() => {
    const obs = new MutationObserver(() => setTokens(readTokens()));
    obs.observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme"] });
    return () => obs.disconnect();
  }, []);
  return tokens;
}

/** True once the page's own faces are ready, so canvas text is set in Hanken Grotesk and Plex Mono. */
function useFontsReady(): boolean {
  const [ready, setReady] = useState(false);
  useEffect(() => {
    let live = true;
    Promise.all([
      document.fonts.load('600 40px "Hanken Grotesk"'),
      document.fonts.load('400 28px "Hanken Grotesk"'),
      document.fonts.load('500 22px "Hanken Grotesk"'),
      document.fonts.load('500 24px "IBM Plex Mono"'),
    ])
      .catch(() => undefined)
      .then(() => live && setReady(true));
    return () => {
      live = false;
    };
  }, []);
  return ready;
}

// ---- the graph data: seeded, so every visit (and every still) draws the same field ----

function rng(seed: number) {
  return () => {
    seed |= 0;
    seed = (seed + 0x6d2b79f5) | 0;
    let t = Math.imul(seed ^ (seed >>> 15), 1 | seed);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

type V2 = [number, number];
const SOURCE: V2 = [-2.2, 0];
const RECEIVERS = 7; // drawn receivers: the shape of a fan-out, not a count from the case
const SECOND_HOP = [1, 3, 4, 6]; // receivers that pass the money on: the case's second hop

function buildGraph(fieldCount: number, spread: number) {
  const rand = rng(25); // alert 25
  const far = (p: V2) => Math.hypot(p[0] - SOURCE[0], p[1] - SOURCE[1]) > 1.1;
  const scatter = (): V2 => {
    for (;;) {
      const p: V2 = [(rand() * 2 - 1) * 11 * spread, (rand() * 2 - 1) * 7.5 * spread + 0.6];
      if (far(p)) return p;
    }
  };
  const field: V2[] = Array.from({ length: fieldCount }, scatter);
  // Pattern accounts start among the field, a few units from the flagged account in any direction.
  const near = (): V2 => {
    const a = rand() * Math.PI * 2;
    const r = 2 + rand() * 3.5 * spread;
    return [SOURCE[0] + r * Math.cos(a), SOURCE[1] + r * Math.sin(a)];
  };
  const fieldEdges: [number, number][] = [];
  const seen = new Set<string>();
  field.forEach((p, i) => {
    const near = field
      .map((q, j) => ({ j, d: Math.hypot(p[0] - q[0], p[1] - q[1]) }))
      .filter((x) => x.j !== i)
      .sort((a, b) => a.d - b.d)
      .slice(0, 2);
    for (const { j } of near) {
      const key = i < j ? `${i}-${j}` : `${j}-${i}`;
      if (!seen.has(key)) {
        seen.add(key);
        fieldEdges.push([i, j]);
      }
    }
  });
  // The pattern: the flagged account fans out to its receivers, some of which pass it on (2 hops).
  const fan: { from: V2; to: V2 }[] = [];
  for (let i = 0; i < RECEIVERS; i++) {
    const a = ((-62 + (124 * i) / (RECEIVERS - 1)) * Math.PI) / 180;
    fan.push({ from: near(), to: [SOURCE[0] + 2.7 * Math.cos(a), SOURCE[1] + 2.7 * Math.sin(a)] });
  }
  const hop2 = SECOND_HOP.map((r) => {
    const a = ((-62 + (124 * r) / (RECEIVERS - 1)) * Math.PI) / 180;
    return { parent: r, from: near(), to: [SOURCE[0] + 4.3 * Math.cos(a), SOURCE[1] + 4.3 * Math.sin(a)] as V2 };
  });
  const dots = fieldEdges.slice(0, Math.round(fieldEdges.length * 0.45)).map((e, k) => ({
    edge: e,
    phase: rand(),
    speed: 0.1 + rand() * 0.14,
    reverse: k % 2 === 1,
  }));
  return { field, fieldEdges, fan, hop2, dots };
}

// ---- canvas textures: the case file, the sign-off and the account label, in the page's faces ----

const FILE_W = 6.4;
const FILE_H = 8.4;
const PX = 160; // texture pixels per world unit
const FIGURE_Y = 0.85; // where the pattern lands on the file

function money(value: number, currency: string) {
  return `${value.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 })} ${currency}`;
}

function drawFile(ctx: CanvasRenderingContext2D, t: Tokens) {
  const W = FILE_W * PX;
  const H = FILE_H * PX;
  const m = 56;
  ctx.fillStyle = t.paper;
  ctx.fillRect(0, 0, W, H);
  ctx.strokeStyle = t.line;
  ctx.lineWidth = 3;
  ctx.strokeRect(1.5, 1.5, W - 3, H - 3);
  // Clearing band: case no., account, amount, score, status.
  ctx.fillStyle = t.teal;
  ctx.fillRect(0, 0, W, 232);
  const cell = (x: number, y: number, label: string, value: string, mono = false) => {
    ctx.fillStyle = t.tealMute;
    ctx.font = '500 22px "Hanken Grotesk"';
    ctx.fillText(label, x, y);
    ctx.fillStyle = t.tealInk;
    ctx.font = mono ? '500 30px "IBM Plex Mono"' : '600 32px "Hanken Grotesk"';
    ctx.fillText(value, x, y + 42);
  };
  cell(m, 62, "Case", STORY.caseNo);
  cell(m + 150, 62, "Account", STORY.account, true);
  cell(m + 480, 62, "Score", STORY.score.toFixed(4), true);
  cell(m, 156, "Amount", money(STORY.amount.value, STORY.amount.currency));
  cell(m + 480, 156, "Status", STORY.recommendation === "escalate" ? "Escalation recommended" : "Close recommended");
  // Figure heading: the pattern sits under it.
  ctx.fillStyle = t.mute;
  ctx.font = '500 22px "IBM Plex Mono"';
  ctx.textAlign = "right";
  ctx.fillText(`${STORY.typology} · ${STORY.hops} hops · get_network`, W - m, 286);
  ctx.textAlign = "left";
  // Claims, each with its source marker.
  const top = (4.2 + 1.0) * PX;
  ctx.strokeStyle = t.line;
  ctx.lineWidth = 2;
  ctx.beginPath();
  ctx.moveTo(m, top - 30);
  ctx.lineTo(W - m, top - 30);
  ctx.stroke();
  const claims: [string, string][] = [
    [`Alert transaction of ${money(STORY.amount.value, STORY.amount.currency)}`, "get_transactions"],
    [`${STORY.typology} within ${STORY.hops} hops of ${STORY.account}`, "get_network"],
    ["Customer profile read", "get_customer_profile"],
    ["Reporting duty cited", STORY.citations[0]],
  ];
  claims.forEach(([text, source], i) => {
    const y = top + 24 + i * 62;
    ctx.fillStyle = t.ink;
    ctx.font = '400 27px "Hanken Grotesk"';
    ctx.fillText(text, m, y);
    ctx.font = '500 20px "IBM Plex Mono"';
    const w = ctx.measureText(source).width + 20;
    ctx.strokeStyle = t.tealOnPaper;
    ctx.lineWidth = 2;
    ctx.strokeRect(W - m - w, y - 24, w, 34);
    ctx.fillStyle = t.tealOnPaper;
    ctx.fillText(source, W - m - w + 10, y);
  });
  // The signature line, empty until a person decides.
  const sy = (4.2 + 3.95) * PX;
  ctx.strokeStyle = t.ink;
  ctx.lineWidth = 2;
  ctx.beginPath();
  ctx.moveTo(m, sy);
  ctx.lineTo(W - m, sy);
  ctx.stroke();
  ctx.fillStyle = t.mute;
  ctx.font = '500 20px "Hanken Grotesk"';
  ctx.fillText("Decision by a named analyst", m, sy + 30);
}

const STAMP_W = FILE_W - 0.7;
const STAMP_H = 0.78;

function drawStamp(ctx: CanvasRenderingContext2D, t: Tokens) {
  const W = STAMP_W * PX;
  const H = STAMP_H * PX;
  ctx.fillStyle = t.paper;
  ctx.fillRect(0, 0, W, H);
  // The guilloche: only signed things carry it (DESIGN.md, security print).
  ctx.fillStyle = t.guilloche;
  for (let x = 0; x < W; x += 6) ctx.fillRect(x, 0, 2, 12);
  ctx.fillStyle = t.ink;
  ctx.font = '600 46px "Hanken Grotesk"';
  const verdict = STORY.recommendation === "escalate" ? "Escalated" : "Closed";
  ctx.fillText(`${verdict} · `, 0, 82);
  const w = ctx.measureText(`${verdict} · `).width;
  ctx.fillText(STORY.deciderInitials, w, 82);
}

function drawLabel(ctx: CanvasRenderingContext2D, t: Tokens) {
  ctx.fillStyle = t.ink;
  ctx.font = '500 36px "IBM Plex Mono"';
  ctx.textAlign = "right";
  ctx.fillText(STORY.account, 250, 40);
}

function useCanvasTexture(w: number, h: number, draw: (c: CanvasRenderingContext2D, t: Tokens) => void, tokens: Tokens, fonts: boolean) {
  // Redrawn into a fresh texture when the theme flips or the faces arrive (rare), never per frame.
  const texture = useMemo(() => {
    const canvas = document.createElement("canvas");
    canvas.width = Math.round(w);
    canvas.height = Math.round(h);
    const ctx = canvas.getContext("2d");
    if (ctx && fonts) draw(ctx, tokens);
    const tex = new THREE.CanvasTexture(canvas);
    tex.colorSpace = THREE.SRGBColorSpace;
    tex.anisotropy = 4;
    return tex;
  }, [w, h, draw, tokens, fonts]);
  useEffect(() => () => texture.dispose(), [texture]);
  return texture;
}

// ---- the scene ----

const disc = new THREE.CircleGeometry(0.13, 28);
const ring = new THREE.RingGeometry(0.13, 0.148, 40);
const dot = new THREE.CircleGeometry(0.05, 12);
const tmp = new THREE.Object3D();
const lerp = (a: number, b: number, t: number) => a + (b - a) * t;

function Story({ progress, phone, frozen }: { progress: RefObject<number>; phone: boolean; frozen: boolean }) {
  const tokens = useTokens();
  const fonts = useFontsReady();
  const graph = useMemo(() => buildGraph(phone ? 56 : 150, phone ? 0.7 : 1), [phone]);
  const windows = useMemo(() => stepWindows(STORY.steps.map((s) => s.seconds)), []);

  const fileTex = useCanvasTexture(FILE_W * PX, FILE_H * PX, drawFile, tokens, fonts);
  const stampTex = useCanvasTexture(STAMP_W * PX, STAMP_H * PX, drawStamp, tokens, fonts);
  const labelTex = useCanvasTexture(256, 56, drawLabel, tokens, fonts);

  const root = useRef<THREE.Group>(null);
  const fieldGroup = useRef<THREE.Group>(null);
  const fieldDiscs = useRef<THREE.InstancedMesh>(null);
  const fieldRings = useRef<THREE.InstancedMesh>(null);
  const fieldLines = useRef<THREE.LineSegments>(null);
  const fieldDots = useRef<THREE.InstancedMesh>(null);
  const pattern = useRef<THREE.Group>(null);
  const patternLines = useRef<THREE.LineSegments>(null);
  const patternDiscs = useRef<THREE.InstancedMesh>(null);
  const patternRings = useRef<THREE.InstancedMesh>(null);
  const patternDots = useRef<THREE.InstancedMesh>(null);
  const sourceRing = useRef<THREE.Mesh>(null);
  const file = useRef<THREE.Mesh>(null);
  const stamp = useRef<THREE.Mesh>(null);
  const shown = useRef(progress.current ?? 0);
  const clock = useRef(0);

  const nPattern = RECEIVERS + SECOND_HOP.length; // pattern nodes besides the source
  const fieldLineGeo = useMemo(() => {
    const pos = new Float32Array(graph.fieldEdges.length * 6);
    graph.fieldEdges.forEach(([a, b], k) => {
      pos.set([...graph.field[a], 0, ...graph.field[b], 0], k * 6);
    });
    const geo = new THREE.BufferGeometry();
    geo.setAttribute("position", new THREE.BufferAttribute(pos, 3));
    return geo;
  }, [graph]);
  const patternLineGeo = useMemo(() => {
    const geo = new THREE.BufferGeometry();
    geo.setAttribute("position", new THREE.BufferAttribute(new Float32Array(nPattern * 6), 3));
    geo.setAttribute("color", new THREE.BufferAttribute(new Float32Array(nPattern * 6), 3));
    return geo;
  }, [nPattern]);
  useEffect(() => () => {
    fieldLineGeo.dispose();
    patternLineGeo.dispose();
  }, [fieldLineGeo, patternLineGeo]);

  // Field accounts do not move on their own: their matrices are set once.
  useLayoutEffect(() => {
    graph.field.forEach((p, i) => {
      tmp.position.set(p[0], p[1], 0.02);
      tmp.scale.setScalar(1);
      tmp.updateMatrix();
      fieldDiscs.current?.setMatrixAt(i, tmp.matrix);
      tmp.position.z = 0.03;
      tmp.updateMatrix();
      fieldRings.current?.setMatrixAt(i, tmp.matrix);
    });
    if (fieldDiscs.current) fieldDiscs.current.instanceMatrix.needsUpdate = true;
    if (fieldRings.current) fieldRings.current.instanceMatrix.needsUpdate = true;
    // Give the pattern's dots their colour buffer before the first draw compiles the material.
    const pd = patternDots.current;
    if (pd) for (let k = 0; k < pd.count; k++) pd.setColorAt(k, new THREE.Color(0, 0, 0));
  }, [graph]);

  const colors = useMemo(() => {
    const ink = new THREE.Color(tokens.ink);
    const faint = new THREE.Color(tokens.bg).lerp(ink, 0.28);
    return { ink, faint, red: new THREE.Color(tokens.red), mix: new THREE.Color() };
  }, [tokens]);

  useFrame((state, dt) => {
    const target = progress.current ?? 0;
    shown.current = frozen ? target : shown.current + (target - shown.current) * Math.min(1, dt * 5);
    const p = shown.current;
    if (!frozen) clock.current += Math.min(dt, 0.05);
    const time = clock.current;

    // Camera along its path; a wider lens on a narrow canvas so the file still fits.
    const cam = state.camera as THREE.PerspectiveCamera;
    const fov = cam.aspect < 0.95 ? 50 : 40;
    if (cam.fov !== fov) {
      cam.fov = fov;
      cam.updateProjectionMatrix();
    }
    const c = cameraAt(p);
    cam.position.set(...c.pos);
    cam.lookAt(...c.look);

    // Beat timing (beat 2's sub-steps follow the recorded call times).
    const inBeat2 = (w: { start: number; end: number }) => smooth(0.25 + w.start * 0.25, 0.25 + w.end * 0.25, p);
    const oneFlow = smooth(0.02, 0.1, p); // beat 1: one flow turns red
    const allRed = inBeat2(windows[0]); // get_transactions: the account's outgoing flows
    const gather = inBeat2(windows[1]); // get_network: the fan-out comes out of the field
    const profile = inBeat2(windows[2]); // get_customer_profile: the account itself
    const flatten = smooth(0.5, 0.64, p); // beat 3: onto the case file
    const fieldAlpha = (1 - 0.88 * gather) * (1 - smooth(0.5, 0.58, p));
    const signed = smooth(0.84, 0.93, p); // beat 4: the person's initials

    // On a narrow canvas the flagged account sits left of centre; nudge the graph right until it
    // lands on the file, so its label stays in frame.
    if (root.current) root.current.position.x = phone ? 1.0 * (1 - flatten) : 0;
    if (fieldGroup.current) {
      fieldGroup.current.visible = fieldAlpha > 0.003;
      fieldGroup.current.scale.setScalar(1 + 0.22 * gather);
    }
    for (const m of [fieldDiscs, fieldRings, fieldDots]) {
      const mat = m.current?.material as THREE.MeshBasicMaterial | undefined;
      if (mat) mat.opacity = fieldAlpha * (m === fieldDots ? 0.7 : 1);
    }
    const fl = fieldLines.current?.material as THREE.LineBasicMaterial | undefined;
    if (fl) fl.opacity = 0.2 * fieldAlpha;

    // Money moving along the field's lines.
    const fd = fieldDots.current;
    if (fd && fieldAlpha > 0.003) {
      graph.dots.forEach((d, k) => {
        const [a, b] = d.edge;
        let u = (d.phase + time * d.speed) % 1;
        if (d.reverse) u = 1 - u;
        const A = graph.field[a];
        const B = graph.field[b];
        tmp.position.set(lerp(A[0], B[0], u), lerp(A[1], B[1], u), 0.015);
        tmp.scale.setScalar(1);
        tmp.updateMatrix();
        fd.setMatrixAt(k, tmp.matrix);
      });
      fd.instanceMatrix.needsUpdate = true;
    }

    // The pattern: its nodes move from the field into the fan, then flatten onto the file.
    const nodes: V2[] = [
      ...graph.fan.map((f) => [lerp(f.from[0], f.to[0], gather), lerp(f.from[1], f.to[1], gather)] as V2),
      ...graph.hop2.map((h) => [lerp(h.from[0], h.to[0], gather), lerp(h.from[1], h.to[1], gather)] as V2),
    ];
    const pos = patternLineGeo.getAttribute("position") as THREE.BufferAttribute;
    const col = patternLineGeo.getAttribute("color") as THREE.BufferAttribute;
    const pd = patternDots.current;
    nodes.forEach((n, k) => {
      const from = k < RECEIVERS ? SOURCE : nodes[graph.hop2[k - RECEIVERS].parent];
      pos.setXYZ(k * 2, from[0], from[1], 0.01);
      pos.setXYZ(k * 2 + 1, n[0], n[1], 0.01);
      const red = k < RECEIVERS ? Math.max(allRed, k === 0 ? oneFlow : 0) : 0;
      const ink = k < RECEIVERS ? 0 : gather;
      colors.mix.copy(colors.faint).lerp(colors.ink, ink).lerp(colors.red, red);
      col.setXYZ(k * 2, colors.mix.r, colors.mix.g, colors.mix.b);
      col.setXYZ(k * 2 + 1, colors.mix.r, colors.mix.g, colors.mix.b);
      tmp.scale.setScalar(1);
      tmp.position.set(n[0], n[1], 0.02);
      tmp.updateMatrix();
      patternDiscs.current?.setMatrixAt(k, tmp.matrix);
      tmp.position.z = 0.03;
      tmp.updateMatrix();
      patternRings.current?.setMatrixAt(k, tmp.matrix);
      if (pd) {
        const u = (k * 0.37 + time * 0.22) % 1;
        tmp.position.set(lerp(from[0], n[0], u), lerp(from[1], n[1], u), 0.015);
        tmp.updateMatrix();
        pd.setMatrixAt(k, tmp.matrix);
        pd.setColorAt(k, colors.mix);
      }
    });
    pos.needsUpdate = true;
    col.needsUpdate = true;
    if (patternDiscs.current) patternDiscs.current.instanceMatrix.needsUpdate = true;
    if (patternRings.current) patternRings.current.instanceMatrix.needsUpdate = true;
    if (pd) {
      pd.instanceMatrix.needsUpdate = true;
      if (pd.instanceColor) pd.instanceColor.needsUpdate = true;
    }
    if (sourceRing.current) sourceRing.current.scale.setScalar(1.5 + 0.35 * profile);

    if (pattern.current) {
      // The pattern's centre is (0, 0) in its own frame; on the file it sits at FIGURE_Y, under half size.
      pattern.current.position.set(0, lerp(0, FIGURE_Y, flatten), 0);
      pattern.current.scale.setScalar(lerp(1, 0.42, flatten));
    }
    if (file.current) {
      const a = smooth(0.52, 0.64, p);
      (file.current.material as THREE.MeshBasicMaterial).opacity = a;
      file.current.scale.setScalar(lerp(0.97, 1, a));
    }
    if (stamp.current) {
      (stamp.current.material as THREE.MeshBasicMaterial).opacity = signed;
      stamp.current.scale.setScalar(lerp(1.08, 1, signed));
    }
  });

  return (
    <group ref={root}>
      <group ref={fieldGroup}>
        <lineSegments ref={fieldLines} geometry={fieldLineGeo}>
          <lineBasicMaterial color={tokens.ink} transparent opacity={0.2} depthWrite={false} />
        </lineSegments>
        <instancedMesh ref={fieldDiscs} args={[disc, undefined, graph.field.length]}>
          <meshBasicMaterial color={tokens.paper} transparent />
        </instancedMesh>
        <instancedMesh ref={fieldRings} args={[ring, undefined, graph.field.length]}>
          <meshBasicMaterial color={tokens.ink} transparent />
        </instancedMesh>
        <instancedMesh ref={fieldDots} frustumCulled={false} args={[dot, undefined, graph.dots.length]}>
          <meshBasicMaterial color={tokens.ink} transparent opacity={0.7} depthWrite={false} />
        </instancedMesh>
      </group>

      {/* Always drawn (at opacity 0 until its beat), so its shader and texture are ready before
          they are needed and the first sight of the file doesn't stall a frame. */}
      <mesh ref={file} position={[0, 0, -0.02]} renderOrder={1}>
        <planeGeometry args={[FILE_W, FILE_H]} />
        <meshBasicMaterial map={fileTex} transparent opacity={0} depthWrite={false} />
      </mesh>

      <group ref={pattern}>
        <lineSegments ref={patternLines} frustumCulled={false} renderOrder={2} geometry={patternLineGeo}>
          <lineBasicMaterial vertexColors transparent depthWrite={false} />
        </lineSegments>
        <instancedMesh ref={patternDiscs} frustumCulled={false} args={[disc, undefined, nPattern]}>
          <meshBasicMaterial color={tokens.paper} />
        </instancedMesh>
        <instancedMesh ref={patternRings} frustumCulled={false} args={[ring, undefined, nPattern]}>
          <meshBasicMaterial color={tokens.ink} />
        </instancedMesh>
        <instancedMesh ref={patternDots} frustumCulled={false} renderOrder={2} args={[dot, undefined, nPattern]}>
          <meshBasicMaterial transparent depthWrite={false} />
        </instancedMesh>
        {/* The flagged account, drawn larger, with its pseudonymised id. */}
        <mesh position={[SOURCE[0], SOURCE[1], 0.05]} scale={1.5} geometry={disc}>
          <meshBasicMaterial color={tokens.paper} />
        </mesh>
        <mesh ref={sourceRing} position={[SOURCE[0], SOURCE[1], 0.06]} scale={1.5} geometry={ring}>
          <meshBasicMaterial color={tokens.ink} />
        </mesh>
        <mesh position={[SOURCE[0] - 1.1, SOURCE[1], 0.05]} renderOrder={2}>
          <planeGeometry args={[1.6, 0.35]} />
          <meshBasicMaterial map={labelTex} transparent depthWrite={false} />
        </mesh>
      </group>

      <mesh ref={stamp} position={[0, -3.62, 0.08]} renderOrder={3}>
        <planeGeometry args={[STAMP_W, STAMP_H]} />
        <meshBasicMaterial map={stampTex} transparent opacity={0} depthWrite={false} />
      </mesh>
    </group>
  );
}

export type SceneProps = {
  /** Scroll progress through the pinned section, 0–1, written by ScrollStory. */
  progress: RefObject<number>;
  /** Run the frame loop only while the section is on screen. */
  active: boolean;
  phone: boolean;
  /** A still capture: no easing toward the scroll, no clock. */
  frozen?: boolean;
  onContextLost: () => void;
};

export default function Scene({ progress, active, phone, frozen = false, onContextLost }: SceneProps) {
  const lost = useRef(onContextLost);
  useEffect(() => {
    lost.current = onContextLost;
  }, [onContextLost]);
  return (
    <Canvas
      flat
      frameloop={active ? "always" : "never"}
      dpr={[1, phone ? 1.5 : 2]}
      gl={{ antialias: true, alpha: true, powerPreference: "high-performance", preserveDrawingBuffer: frozen }}
      camera={{ fov: 40, near: 0.1, far: 100, position: [0, -14, 12] }}
      onCreated={({ gl }) => {
        gl.setClearColor(0x000000, 0);
        gl.domElement.addEventListener("webglcontextlost", (e) => {
          e.preventDefault();
          lost.current();
        });
      }}
    >
      <Story progress={progress} phone={phone} frozen={frozen} />
    </Canvas>
  );
}
