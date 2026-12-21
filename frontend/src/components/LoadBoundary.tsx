import { Component, type ReactNode } from "react";

import { StatusScreen } from "./StatusScreen";

/** Shows `fallback` when its children cannot be loaded or drawn, instead of React blanking the whole page.
 * A new `resetKey` (the path) tries again, so one broken page does not stick to the next one. */
export class LoadBoundary extends Component<{ children: ReactNode; fallback: ReactNode; resetKey?: string }, { failed: boolean }> {
  state = { failed: false };
  static getDerivedStateFromError() { return { failed: true }; }
  componentDidUpdate(prev: { resetKey?: string }) {
    if (this.state.failed && prev.resetKey !== this.props.resetKey) this.setState({ failed: false });
  }
  render() { return this.state.failed ? this.props.fallback : this.props.children; }
}

/** React remembers a failed page download, so only a reload can fetch it again. */
export function PageFailed() {
  return (
    <StatusScreen title="This page did not load">
      <p role="alert">Check your connection, then reload.</p>
      <button type="button" className="btn btn-primary" onClick={() => window.location.reload()}>Reload the page</button>
    </StatusScreen>
  );
}
