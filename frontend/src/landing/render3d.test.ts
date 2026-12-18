import { beatAt, cameraAt, canRender3D, stepsLit } from "./render3d";

test("canRender3D is false without WebGL", () => {
  expect(canRender3D({ webgl: false, reducedMotion: false })).toBe(false);
});

test("canRender3D is false with reduced motion", () => {
  expect(canRender3D({ webgl: true, reducedMotion: true })).toBe(false);
});

test("canRender3D is false under 4 GB device memory", () => {
  expect(canRender3D({ webgl: true, reducedMotion: false, deviceMemoryGb: 2 })).toBe(false);
});

test("canRender3D is true with WebGL, no reduced motion and memory unknown", () => {
  expect(canRender3D({ webgl: true, reducedMotion: false })).toBe(true);
});

test("beatAt maps 0 → 0, 0.24 → 0, 0.25 → 1, 0.6 → 2, 0.99 → 3, 1.4 → 3, -0.2 → 0", () => {
  expect(beatAt(0)).toBe(0);
  expect(beatAt(0.24)).toBe(0);
  expect(beatAt(0.25)).toBe(1);
  expect(beatAt(0.6)).toBe(2);
  expect(beatAt(0.99)).toBe(3);
  expect(beatAt(1.4)).toBe(3);
  expect(beatAt(-0.2)).toBe(0);
});

test("stepsLit lights the steps in order through the investigate beat", () => {
  const seconds = [3, 1, 1];
  expect(stepsLit(0.1, seconds)).toBe(0);
  expect(stepsLit(0.25, seconds)).toBe(1);
  expect(stepsLit(0.25 + 0.25 * 0.6, seconds)).toBe(2);
  expect(stepsLit(0.49, seconds)).toBe(3);
  expect(stepsLit(0.8, seconds)).toBe(3);
});

test("cameraAt starts wide and ends square-on above the file", () => {
  expect(cameraAt(0).pos).toEqual([0, -14, 12]);
  const end = cameraAt(1);
  expect(end.pos[0]).toBe(0);
  expect(end.pos[1]).toBe(end.look[1]);
});
