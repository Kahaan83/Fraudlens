import type { Schemas } from "./api";

type Hold = Schemas["HoldOut"];
export type Tone = "ok" | "soon" | "overdue";

const MIN = 60_000;
const HOUR = 60 * MIN;
const SOON = 48 * HOUR;

/** overdue if the deadline has passed, soon inside 48 hours, otherwise ok. */
export function deadlineTone(msLeft: number): Tone {
  if (msLeft < 0) return "overdue";
  if (msLeft < SOON) return "soon";
  return "ok";
}

function span(ms: number) {
  const minutes = Math.round(Math.abs(ms) / MIN);
  const d = Math.floor(minutes / 1440);
  const h = Math.floor((minutes % 1440) / 60);
  return d > 0 ? `${d} d ${h} h` : `${h} h ${minutes % 60} min`;
}

/** "1 d 6 h left", "5 h 12 min left", "overdue by 1 d 2 h". */
export function countdownText(msLeft: number) {
  return msLeft < 0 ? `overdue by ${span(msLeft)}` : `${span(msLeft)} left`;
}

/**
 * The demo clock's time now. The API sends its demo now (database time plus the admin's offset);
 * from then on it runs at real speed, so add the real time since that answer arrived.
 */
export function demoNow(serverNow: string, fetchedAt: number, realNow: number = Date.now()) {
  return Date.parse(serverNow) + (realNow - fetchedAt);
}

/** The one deadline that matters in each state; `toned` deadlines are the bank's obligations. */
export function activeDeadline(hold: Hold): { label: string; at: string; toned: boolean } | null {
  switch (hold.state) {
    case "hold_placed":
      return hold.notified_at ? { label: "Notice takes effect", at: hold.notified_at, toned: false } : null;
    case "awaiting_explanation":
    case "explanation_overdue":
      return hold.explanation_due ? { label: "Customer's explanation due", at: hold.explanation_due, toned: true } : null;
    case "under_decision":
      return hold.decision_due ? { label: "Bank's decision due", at: hold.decision_due, toned: true } : null;
    case "referred_ncrp":
    case "release_due":
      return hold.release_due ? { label: "Release allowed from", at: hold.release_due, toned: false } : null;
    case "released":
    case "archived":
      return hold.retain_until ? { label: "Keep records until", at: hold.retain_until, toned: false } : null;
    default:
      return null;
  }
}
