/** Facts the public pages repeat. Change the booth number here once it is assigned. */
export const SITE = {
  name: "FraudLens",
  team: "Team FraudLens",
  booth: "—",
  people: [
    { name: "Kahaan Shah", role: "Agent, tool server, backend, web app, evaluation runs" },
    { name: "Hitaksh Thaker", role: "Detection model, regulatory corpus, replay, mule holds, evaluation design" },
  ],
  email: "kahaanshah83@gmail.com",
  repo: "https://github.com/Kahaan83/Fraudlens",
  slides: "/fraudlens-slides.pdf",
  url: "https://fraudlens-isp.vercel.app/",
  course: "ISP 2026 · final review 24 Dec 2026",
};

export const PAGES = [
  { path: "/how", label: "How it works" },
  { path: "/demo", label: "Demo" },
  { path: "/trust", label: "Trust" },
  { path: "/team", label: "Team" },
] as const;

/** True when the browser can make a WebGL context. Kept out of NightSky so three.js stays lazy. */
export function webglAvailable(): boolean {
  try {
    const c = document.createElement("canvas");
    const gl = c.getContext("webgl2") || c.getContext("webgl");
    // Free the probe's context at once, so it never counts against the browser's live-context limit.
    gl?.getExtension("WEBGL_lose_context")?.loseContext();
    return !!gl;
  } catch {
    return false;
  }
}
