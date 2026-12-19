import { readFileSync } from "node:fs";

import { act, fireEvent, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { MemoryRouter, Route, Routes } from "react-router-dom";

import { AuthProvider } from "../lib/auth";
import { getAccessToken } from "../lib/supabase";
import { Admin } from "../pages/Admin";
import { Evaluation } from "../pages/Evaluation";
import { me } from "../test/fixtures";
import { server } from "../test/server";
import { DesktopOnly } from "./DesktopOnly";
import { Shell } from "./Shell";

vi.mock("../lib/supabase", () => ({
  getAccessToken: vi.fn(),
  onAuthChange: vi.fn(() => () => {}),
  signOut: vi.fn(),
}));

function mockMedia(matches: boolean) {
  window.matchMedia = ((q: string) => ({
    matches, media: q, onchange: null,
    addEventListener: () => {}, removeEventListener: () => {}, addListener: () => {}, removeListener: () => {}, dispatchEvent: () => false,
  })) as unknown as typeof window.matchMedia;
}

/** A matchMedia whose answer can change, so a test can resize the window. */
function liveMedia(start: boolean) {
  let matches = start;
  const listeners = new Set<() => void>();
  window.matchMedia = ((q: string) => ({
    get matches() { return matches; }, media: q, onchange: null,
    addEventListener: (_: string, fn: () => void) => listeners.add(fn),
    removeEventListener: (_: string, fn: () => void) => listeners.delete(fn),
    addListener: () => {}, removeListener: () => {}, dispatchEvent: () => false,
  })) as unknown as typeof window.matchMedia;
  return (next: boolean) => { matches = next; act(() => listeners.forEach((fn) => fn())); };
}

beforeEach(() => vi.mocked(getAccessToken).mockResolvedValue("token"));
afterEach(() => { Reflect.deleteProperty(window, "matchMedia"); });

function renderShell(role: "analyst" | "reviewer" | "admin") {
  server.use(http.get("*/api/users/me", () => HttpResponse.json(me(role))));
  return render(
    <MemoryRouter initialEntries={["/holds"]}><AuthProvider>
      <Routes><Route element={<Shell />}><Route path="/holds" element={<main>holds</main>} /><Route path="/str" element={<main>str page</main>} /></Route></Routes>
    </AuthProvider></MemoryRouter>,
  );
}

test("on a phone the rail becomes a bottom tab bar with only the role's pages", async () => {
  mockMedia(true);
  const { container } = renderShell("reviewer");
  const bar = await screen.findByRole("navigation", { name: "Main" });
  expect(bar).toHaveClass("tabbar");
  expect(container.querySelector(".rail")).toBeNull();
  const links = within(bar).getAllByRole("link").map((a) => a.textContent);
  expect(links).toEqual(["STR review", "Mule holds", "Evaluation"]);
  expect(within(bar).queryByText("Alert queue")).toBeNull();
  expect(within(bar).queryByText("Admin")).toBeNull();
});

test("the tab bar links are at least 44px tall", async () => {
  mockMedia(true);
  const { container } = renderShell("analyst");
  await screen.findByRole("link", { name: "Mule holds" });
  expect(container.querySelectorAll(".tabbar a").length).toBe(3);
  // jsdom lays nothing out, so the 44px floor (56px) is checked in app.css.
  const css = readFileSync("src/styles/app.css", "utf8");
  expect(css).toMatch(/\.tabbar a \{[^}]*min-height: 56px/);
});

test("the menu says its state, holds theme and sign out, and Escape closes it", async () => {
  mockMedia(true);
  renderShell("analyst");
  const btn = await screen.findByRole("button", { name: "Menu" });
  expect(btn).toHaveAttribute("aria-expanded", "false");
  await userEvent.click(btn);
  expect(btn).toHaveAttribute("aria-expanded", "true");
  expect(screen.getByRole("button", { name: "Sign out" })).toBeInTheDocument();
  expect(screen.getByRole("button", { name: /theme/ })).toBeInTheDocument();
  await userEvent.keyboard("{Escape}");
  expect(btn).toHaveAttribute("aria-expanded", "false");
  expect(screen.queryByRole("button", { name: "Sign out" })).toBeNull();
});

test("on a desktop the rail stays", async () => {
  mockMedia(false);
  const { container } = renderShell("admin");
  await screen.findByText("Admin");
  expect(container.querySelector(".rail")).not.toBeNull();
  expect(container.querySelector(".tabbar")).toBeNull();
});

test("DesktopOnly shows the note on a phone and the children on a desktop", () => {
  mockMedia(true);
  const { unmount } = render(<DesktopOnly what="the network graph"><p>graph</p></DesktopOnly>);
  expect(screen.getByText("Best on a larger screen: the network graph needs the width.")).toBeInTheDocument();
  expect(screen.queryByText("graph")).toBeNull();
  unmount();
  mockMedia(false);
  render(<DesktopOnly what="the network graph"><p>graph</p></DesktopOnly>);
  expect(screen.getByText("graph")).toBeInTheDocument();
  expect(screen.queryByText(/Best on a larger screen/)).toBeNull();
});

test("Admin and Evaluation show the note on a phone", () => {
  mockMedia(true);
  const { unmount } = render(<MemoryRouter><AuthProvider><Admin /></AuthProvider></MemoryRouter>);
  expect(screen.getByText(/Best on a larger screen/)).toBeInTheDocument();
  unmount();
  render(<MemoryRouter><Evaluation /></MemoryRouter>);
  expect(screen.getByText(/Best on a larger screen/)).toBeInTheDocument();
});

test("useIsPhone is false without matchMedia", () => {
  render(<DesktopOnly what="x"><p>kids</p></DesktopOnly>);
  expect(screen.getByText("kids")).toBeInTheDocument();
});

test("the phone menu closes on a route change", async () => {
  mockMedia(true);
  renderShell("reviewer");
  await userEvent.click(await screen.findByRole("button", { name: "Menu" }));
  expect(screen.getByRole("button", { name: "Sign out" })).toBeInTheDocument();
  await userEvent.click(screen.getByRole("link", { name: "STR review" }));
  expect(screen.getByText("str page")).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Menu" })).toHaveAttribute("aria-expanded", "false");
});

test("the phone menu closes on a pointerdown outside it, not inside it", async () => {
  mockMedia(true);
  renderShell("analyst");
  const btn = await screen.findByRole("button", { name: "Menu" });
  await userEvent.click(btn);
  fireEvent.pointerDown(screen.getByRole("button", { name: "Sign out" }));
  expect(btn).toHaveAttribute("aria-expanded", "true");
  fireEvent.pointerDown(screen.getByText("holds"));
  expect(btn).toHaveAttribute("aria-expanded", "false");
});

test("the phone menu closes after the theme toggle", async () => {
  mockMedia(true);
  renderShell("analyst");
  const btn = await screen.findByRole("button", { name: "Menu" });
  await userEvent.click(btn);
  await userEvent.click(screen.getByRole("button", { name: /theme/ }));
  expect(btn).toHaveAttribute("aria-expanded", "false");
});

test("the phone menu is closed again when the width leaves phone and returns", async () => {
  const resize = liveMedia(true);
  renderShell("analyst");
  await userEvent.click(await screen.findByRole("button", { name: "Menu" }));
  resize(false);
  expect(screen.queryByRole("button", { name: "Menu" })).toBeNull();
  resize(true);
  expect(screen.getByRole("button", { name: "Menu" })).toHaveAttribute("aria-expanded", "false");
});
