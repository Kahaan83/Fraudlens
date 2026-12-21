import { render, screen } from "@testing-library/react";
import { lazy, Suspense } from "react";

import { LoadBoundary, PageFailed } from "./LoadBoundary";

beforeEach(() => { vi.spyOn(console, "error").mockImplementation(() => {}); });
afterEach(() => { vi.restoreAllMocks(); });

const Broken = lazy(() => Promise.reject<{ default: () => null }>(new Error("Failed to fetch dynamically imported module")));

test("a page that cannot be downloaded says so and leaves the rest of the screen alone", async () => {
  render(<><p>menu</p><LoadBoundary fallback={<PageFailed />}><Suspense fallback={null}><Broken /></Suspense></LoadBoundary></>);
  expect(await screen.findByRole("button", { name: "Reload the page" })).toBeInTheDocument();
  expect(screen.getByText("menu")).toBeInTheDocument();
});

test("moving to another page clears the failure", async () => {
  const page = (path: string, child: React.ReactNode) => (
    <LoadBoundary fallback={<PageFailed />} resetKey={path}><Suspense fallback={null}>{child}</Suspense></LoadBoundary>
  );
  const { rerender } = render(page("/a", <Broken />));
  await screen.findByRole("button", { name: "Reload the page" });
  rerender(page("/b", <p>page b</p>));
  expect(await screen.findByText("page b")).toBeInTheDocument();
});
