import { countdownText, deadlineTone, demoNow } from "./deadlines";

const H = 3_600_000;

test("deadlineTone thresholds", () => {
  expect(deadlineTone(-1)).toBe("overdue");
  expect(deadlineTone(0)).toBe("soon");
  expect(deadlineTone(48 * H - 1)).toBe("soon");
  expect(deadlineTone(48 * H)).toBe("ok");
  expect(deadlineTone(7 * 24 * H)).toBe("ok");
});

test("countdown text", () => {
  expect(countdownText(30 * H + 5 * 60_000)).toBe("1 d 6 h left");
  expect(countdownText(5 * H + 12 * 60_000)).toBe("5 h 12 min left");
  expect(countdownText(-(26 * H))).toBe("overdue by 1 d 2 h");
  expect(countdownText(-(20 * 60_000))).toBe("overdue by 0 h 20 min");
});

test("demo time moves on from the server's demo now at real speed", () => {
  const server = "2026-12-20T00:00:00Z";
  const fetchedAt = Date.parse("2026-12-16T10:00:00Z");
  expect(demoNow(server, fetchedAt, fetchedAt + 90_000)).toBe(Date.parse(server) + 90_000);
});
