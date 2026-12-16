import type { ReactNode } from "react";

/** A full-page message: loading, no account, or an error. */
export function StatusScreen({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <main className="status-screen" aria-busy={title === "Loading"}>
      <div className="status-card">
        <h1>{title}</h1>
        {children}
      </div>
    </main>
  );
}
