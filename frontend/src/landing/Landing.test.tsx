import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";

import Landing from "./Landing";
import { RUN, toolMs } from "./site/run";
import { SITE } from "./site/site";
import { reasons } from "./site/TransferReport";
import { rupees, TRANSFERS, when } from "./site/transfers";

vi.mock("../lib/supabase", () => ({
  getAccessToken: vi.fn(async () => null),
  onAuthChange: vi.fn(() => () => {}),
  signIn: vi.fn(),
  signOut: vi.fn(),
}));

function at(path: string) {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <Landing />
    </MemoryRouter>,
  );
}

test("home pitches the product, names the team and booth, and offers Try it", () => {
  at("/");
  expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("AML investigator");
  expect(screen.getAllByText(new RegExp(`${SITE.team} · Booth`)).length).toBeGreaterThan(0);
  const tryIt = screen.getAllByRole("link", { name: "Try it" });
  expect(tryIt[0]).toHaveAttribute("href", "/demo");
});

test("every public page has its own heading and the shared nav", () => {
  for (const [path, heading] of [
    ["/how", "How FraudLens works"],
    ["/demo", "Watch a real run"],
    ["/trust", "How far to trust it"],
    ["/team", "Who built FraudLens"],
  ]) {
    const { unmount } = at(path);
    expect(screen.getByRole("heading", { level: 1, name: heading })).toBeInTheDocument();
    for (const label of ["How it works", "Demo", "Trust", "Team"]) {
      expect(screen.getAllByRole("link", { name: label }).length).toBeGreaterThan(0);
    }
    unmount();
  }
});

test("demo labels the data synthetic and warns against real details", () => {
  at("/demo");
  expect(screen.getByRole("note")).toHaveTextContent(/Synthetic data/);
  expect(screen.getByRole("note")).toHaveTextContent(/Don't enter real account details/);
});

test("how it works names the human approval points", () => {
  at("/how");
  expect(screen.getByRole("heading", { name: "Where a person has to approve" })).toBeInTheDocument();
  expect(screen.getByText("Escalate or close")).toBeInTheDocument();
});

test("trust carries the disclaimer and the score-only comparison", () => {
  at("/trust");
  expect(screen.getByText("Not financial advice.")).toBeInTheDocument();
  expect(screen.getByText("Score threshold alone")).toBeInTheDocument();
});

test("team links the repo, both emails and QR code, and no slides", () => {
  at("/team");
  expect(screen.getByRole("link", { name: /github.com\/Kahaan83\/Fraudlens/ })).toHaveAttribute("href", SITE.repo);
  for (const email of ["kahaanshah83@gmail.com", "hitaksh.t@ahduni.edu.in"]) {
    // The Team page's row and the footer.
    const links = screen.getAllByRole("link", { name: new RegExp(email) });
    expect(links).toHaveLength(2);
    for (const link of links) expect(link).toHaveAttribute("href", `mailto:${email}`);
  }
  expect(screen.queryByRole("link", { name: /slides|deck/i })).not.toBeInTheDocument();
  expect(screen.getByRole("img", { name: /QR code/ })).toHaveAttribute("src", "/qr-site.svg");
});

test("the recorded run adds up", () => {
  expect(RUN.steps).toHaveLength(5);
  expect(toolMs).toBe(6100);
  expect(toolMs).toBeLessThan(RUN.totalSeconds * 1000);
});

test("home turns a drum of twelve real transfers, four labelled laundering", () => {
  at("/");
  const drum = screen.getByRole("region", { name: /Twelve transfers/ });
  expect(drum).toHaveAttribute("tabindex", "0");
  expect(within(drum).getAllByRole("article")).toHaveLength(12);
  expect(within(drum).getAllByText("Labelled laundering")).toHaveLength(4);
  expect(within(drum).getByText("₹1,18,138.68")).toBeInTheDocument();
});

test("on a phone a short sideways swipe turns the drum one card, and a swipe the page takes leaves it alone", async () => {
  at("/");
  const drum = screen.getByRole("region", { name: /Twelve transfers/ });
  drum.style.setProperty("--flat", "1");
  const turned = () => Number(/rotateX\(calc\(var\(--up\) \* ([-\d.]+)deg/.exec(drum.querySelector<HTMLElement>(".drum-rot")!.style.transform)![1]);
  const touch = (x: number, y: number) => ({ pointerId: 1, pointerType: "touch", button: 0, clientX: x, clientY: y });
  await waitFor(() => expect(turned()).toBeCloseTo(34.35, 2), { timeout: 4000 });

  fireEvent.pointerDown(drum, touch(200, 300));
  fireEvent.pointerMove(drum, touch(150, 300));
  await new Promise((r) => setTimeout(r, 120)); // held still, so there is no throw
  fireEvent.pointerUp(drum, touch(150, 300));
  await waitFor(() => expect(turned()).toBeCloseTo(60, 2), { timeout: 4000 });

  fireEvent.pointerDown(drum, touch(200, 300));
  fireEvent.pointerMove(drum, touch(190, 290));
  fireEvent.pointerCancel(drum, touch(190, 290));
  await waitFor(() => expect(turned()).toBeCloseTo(60, 2), { timeout: 4000 });
}, 15000);

test("a tapped card opens on the click, not on finger-up, so that click cannot land on the new report", () => {
  at("/");
  const drum = screen.getByRole("region", { name: /Twelve transfers/ });
  const card = within(drum).getAllByRole("article")[1];
  document.elementFromPoint = () => card;
  const touch = { pointerId: 1, pointerType: "touch", button: 0, clientX: 200, clientY: 300 };
  fireEvent.pointerDown(drum, touch);
  fireEvent.pointerUp(drum, touch);
  expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  fireEvent.click(drum);
  expect(screen.getByRole("dialog")).toHaveTextContent("₹1,18,138.68");
  Reflect.deleteProperty(document, "elementFromPoint");
});

test("transfer amounts use Indian digit grouping and times read as stored", () => {
  expect(rupees(1081839.8)).toBe("₹10,81,839.80");
  expect(when("2022-09-09 04:38")).toBe("9 Sep 2022, 04:38");
  expect(TRANSFERS.filter((t) => t.laundering).every((t) => t.score > 0.8)).toBe(true);
});

test("Enter on the drum opens a plain-language report: what happened, why it was flagged, whether that was right", async () => {
  at("/");
  const drum = screen.getByRole("region", { name: /Twelve transfers/ });
  drum.focus();
  fireEvent.keyDown(drum, { key: "Enter" });
  const report = await screen.findByRole("dialog");
  expect(report).toHaveTextContent(/Account ACC-\w{4} sent ₹[\d,.]+ to account ACC-\w{4} by /);
  expect(report).toHaveTextContent(/Why it (was|wasn't) flagged/);
  expect(report).toHaveTextContent(/Was it right\?/);
  expect(report).toHaveTextContent(/The AI assistant has not looked at this payment/);
  fireEvent.click(within(report).getByRole("button", { name: "Close" }));
  expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
});

test("an unflagged transfer says why it was left alone", () => {
  const plain = reasons(TRANSFERS[3]);
  expect(plain[0]).toMatch(/risk score of 0 out of 100.*this one was nowhere near the list\.$/);
  expect(plain.join(" ")).not.toMatch(/warning sign|hide it/);
});
