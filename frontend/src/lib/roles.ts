import type { Role } from "./api";

/** Where each role lands after sign-in, and where it is sent when a page is not for it.
 *  Reviewers cannot read /alerts (403), so their home is the STR queue. */
export function roleHome(role: Role): string {
  return role === "reviewer" ? "/str" : "/alerts";
}
