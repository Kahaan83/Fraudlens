/** Pure helpers for the scroll story. No three.js here, so the fallback path never loads it. */

export type Beat = 0 | 1 | 2 | 3;

/** The live scene runs only with WebGL, without reduced motion, and on 4 GB of memory or more
 *  (unknown memory counts as enough: Safari and Firefox don't report it). */
export function canRender3D(env: { webgl: boolean; reducedMotion: boolean; deviceMemoryGb?: number }): boolean {
  if (!env.webgl || env.reducedMotion) return false;
  return env.deviceMemoryGb === undefined || env.deviceMemoryGb >= 4;
}

const clamp01 = (x: number) => Math.min(1, Math.max(0, x));

/** Scroll progress 0–1 split into four equal beats, clamped. */
export function beatAt(progress: number): Beat {
  return Math.min(3, Math.floor(clamp01(progress) * 4)) as Beat;
}

/** How far through its own beat the scroll is, 0–1. */
export function beatLocal(progress: number, beat: Beat): number {
  return clamp01(clamp01(progress) * 4 - beat);
}

/** 0 at `a`, 1 at `b`, eased in between. */
export function smooth(a: number, b: number, x: number): number {
  const t = clamp01((x - a) / (b - a));
  return t * t * (3 - 2 * t);
}

/** Where each step's window starts and ends inside beat 2 (investigate), proportional to its
 *  recorded seconds, so a slow call takes more scroll. The last step ends at 0.85 of the beat. */
export function stepWindows(seconds: number[]): { start: number; end: number }[] {
  const total = seconds.reduce((a, b) => a + b, 0);
  let at = 0;
  return seconds.map((s) => {
    const w = { start: (at / total) * 0.85, end: ((at + s) / total) * 0.85 };
    at += s;
    return w;
  });
}

/** How many steps have lit at this scroll progress: 0 before beat 2, all of them after it. */
export function stepsLit(progress: number, seconds: number[]): number {
  if (progress < 0.25) return 0;
  if (progress >= 0.5) return seconds.length;
  const t = beatLocal(progress, 1);
  return stepWindows(seconds).filter((w) => t >= w.start).length;
}

type Vec = [number, number, number];
/** The camera path: a wide tilted view, a dive toward the red flow, then top-down onto the case file,
 *  ending square-on, a little closer, with the whole file in frame for the sign-off. */
const CAMERA: { p: number; pos: Vec; look: Vec }[] = [
  { p: 0.0, pos: [0, -14, 12], look: [0, 0.6, 0] },
  { p: 0.18, pos: [0, -12.5, 10.5], look: [0, 0.4, 0] },
  { p: 0.4, pos: [1.2, -7.5, 7], look: [0.4, 0.4, 0] },
  { p: 0.5, pos: [0.6, -5.2, 9.5], look: [0, 0.3, 0] },
  { p: 0.66, pos: [0, -0.01, 12.6], look: [0, 0, 0] },
  { p: 0.82, pos: [0, -0.01, 12.6], look: [0, 0, 0] },
  { p: 1.0, pos: [0, 0, 12.4], look: [0, 0, 0] }, // the whole file: clearing band to sign-off
];

export function cameraAt(progress: number): { pos: Vec; look: Vec } {
  const p = clamp01(progress);
  let i = 0;
  while (i < CAMERA.length - 2 && p > CAMERA[i + 1].p) i++;
  const a = CAMERA[i];
  const b = CAMERA[i + 1];
  const t = smooth(a.p, b.p, p);
  const mix = (u: Vec, v: Vec) => u.map((x, k) => x + (v[k] - x) * t) as Vec;
  return { pos: mix(a.pos, b.pos), look: mix(a.look, b.look) };
}
