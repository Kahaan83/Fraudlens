import { useCallback, useEffect, useRef, useState } from "react";

import { RUN, toolMs } from "./run";

/** The run's timeline at its recorded pace: the model's own thinking time (wall time minus tool time)
 *  is spread evenly before each tool call and before the report. */
const thinkMs = (RUN.totalSeconds * 1000 - toolMs) / (RUN.steps.length + 1);

export type ReplayState = {
  /** Steps finished. */
  done: number;
  /** The step now running, or -1. */
  active: number;
  /** "thinking" before a call, "calling" while a tool runs. */
  phase: "idle" | "thinking" | "calling" | "report";
  elapsedMs: number;
};

const START: ReplayState = { done: 0, active: -1, phase: "idle", elapsedMs: 0 };

function stateAt(ms: number): ReplayState {
  let at = 0;
  for (let i = 0; i < RUN.steps.length; i++) {
    if (ms < at + thinkMs) return { done: i, active: i, phase: "thinking", elapsedMs: ms };
    at += thinkMs;
    if (ms < at + RUN.steps[i].ms) return { done: i, active: i, phase: "calling", elapsedMs: ms };
    at += RUN.steps[i].ms;
  }
  if (ms < at + thinkMs) return { done: RUN.steps.length, active: -1, phase: "thinking", elapsedMs: ms };
  return { done: RUN.steps.length, active: -1, phase: "report", elapsedMs: Math.min(ms, RUN.totalSeconds * 1000) };
}

export const RUN_MS = RUN.totalSeconds * 1000;

/** The finished run: what the case view shows once the report is ready. */
export const FINISHED: ReplayState = stateAt(RUN_MS + 1);

/** Plays the run once at `speed` times real time. */
export function useReplay(speed = 1) {
  const [state, setState] = useState<ReplayState>(START);
  const [playing, setPlaying] = useState(false);
  const raf = useRef(0);
  const t0 = useRef(0);

  const stop = useCallback(() => {
    cancelAnimationFrame(raf.current);
    setPlaying(false);
  }, []);

  const play = useCallback(() => {
    cancelAnimationFrame(raf.current);
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
      setState(stateAt(RUN_MS + 1));
      return;
    }
    setPlaying(true);
    t0.current = performance.now();
    const tick = (now: number) => {
      const ms = (now - t0.current) * speed;
      const s = stateAt(ms);
      setState((prev) => (prev.phase === s.phase && prev.active === s.active && prev.done === s.done && Math.abs(prev.elapsedMs - s.elapsedMs) < 90 ? prev : s));
      if (s.phase === "report") setPlaying(false);
      else raf.current = requestAnimationFrame(tick);
    };
    raf.current = requestAnimationFrame(tick);
  }, [speed]);

  const finish = useCallback(() => {
    cancelAnimationFrame(raf.current);
    setPlaying(false);
    setState(stateAt(RUN_MS + 1));
  }, []);

  useEffect(() => () => cancelAnimationFrame(raf.current), []);
  return { state, playing, play, stop, finish };
}

/** Calls `onEnter` the first time the element scrolls into view. */
export function useOnceInView<T extends Element>(onEnter: () => void) {
  const ref = useRef<T>(null);
  const fired = useRef(false);
  useEffect(() => {
    const el = ref.current;
    if (!el || fired.current) return;
    if (typeof IntersectionObserver === "undefined") {
      fired.current = true;
      onEnter();
      return;
    }
    const io = new IntersectionObserver(
      (entries) => {
        if (entries.some((e) => e.isIntersecting) && !fired.current) {
          fired.current = true;
          onEnter();
          io.disconnect();
        }
      },
      { threshold: 0.35 },
    );
    io.observe(el);
    return () => io.disconnect();
  }, [onEnter]);
  return ref;
}
