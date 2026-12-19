import type { ReactNode } from "react";

import { useIsPhone } from "../lib/useIsPhone";

/** On a phone, a one-line note instead of content that needs the width. */
export function DesktopOnly({ what, children }: { what: string; children: ReactNode }) {
  const phone = useIsPhone();
  if (!phone) return <>{children}</>;
  return <p className="desktop-only-note" role="note">Best on a larger screen: {what} needs the width.</p>;
}
