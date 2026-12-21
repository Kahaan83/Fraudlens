import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import { ScrollStory } from "./ScrollStory";
import { BEATS } from "./story";

// Pretend this browser can run the scene; the scene itself is a stand-in that can lose its context
// (inside the aria-hidden canvas box, hence `hidden: true`).
vi.mock("./render3d", async (orig) => ({ ...(await orig<typeof import("./render3d")>()), canRender3D: () => true }));
const scene = vi.hoisted(() => ({ throws: false }));
vi.mock("./Scene", () => ({
  default: ({ onContextLost }: { onContextLost: () => void }) => {
    if (scene.throws) throw new Error("Error creating WebGL context.");
    return <button onClick={onContextLost}>lose context</button>;
  },
}));

beforeAll(() => {
  vi.stubGlobal(
    "IntersectionObserver",
    class {
      observe() {}
      disconnect() {}
    },
  );
});
afterAll(() => vi.unstubAllGlobals());

test("the live story keeps every beat's title as page text", async () => {
  render(<ScrollStory />);
  expect(await screen.findByRole("button", { name: "lose context", hidden: true })).toBeInTheDocument();
  expect(screen.getByRole("region", { name: "How a case goes through FraudLens" })).toBeInTheDocument();
  for (const beat of BEATS) expect(screen.getByRole("heading", { name: beat.title })).toBeInTheDocument();
});

test("a lost WebGL context switches to the four stills", async () => {
  render(<ScrollStory />);
  await userEvent.click(await screen.findByRole("button", { name: "lose context", hidden: true }));
  expect(screen.getByTestId("story-stills")).toBeInTheDocument();
  for (const beat of BEATS) expect(screen.getByRole("heading", { name: beat.title })).toBeVisible();
});

test("a scene that fails to start shows the four stills, not a blank page", async () => {
  scene.throws = true;
  const quiet = vi.spyOn(console, "error").mockImplementation(() => {});
  try {
    render(<ScrollStory />);
    expect(await screen.findByTestId("story-stills")).toBeInTheDocument();
    for (const beat of BEATS) expect(screen.getByRole("heading", { name: beat.title })).toBeVisible();
  } finally {
    scene.throws = false;
    quiet.mockRestore();
  }
});

test("?still=N capture mode is off outside dev builds", async () => {
  window.history.pushState({}, "", "/?still=2");
  vi.stubEnv("DEV", false);
  try {
    render(<ScrollStory />);
    expect(await screen.findByRole("button", { name: "lose context", hidden: true })).toBeInTheDocument();
    expect(document.querySelector(".story-still-capture")).toBeNull();
  } finally {
    vi.unstubAllEnvs();
    window.history.pushState({}, "", "/");
  }
});
