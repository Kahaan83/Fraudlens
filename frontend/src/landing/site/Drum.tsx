import type { CSSProperties } from "react";
import { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";

import { TransferReport } from "./TransferReport";
import { rupees, TRANSFERS, when } from "./transfers";

/* The home hero's drum: twelve transfer cards on a cylinder whose axis runs across the screen, built
   from CSS 3D transforms so the text stays sharp and no second WebGL context is needed.

   Geometry, in design pixels at scale k = 1 (the whole drum is sized in em, and the stage's font-size
   is 10px * k): cards 282 square, radius R = 698, 30 degrees between cards, the viewer 1510 px in front
   of the front-most point. Card i sits at rotateX(-30i) translateZ(R) inside translateZ(-R)
   rotateX(angle), so the card facing the visitor is drawn at exactly 1:1.

   A click (a press that barely moves) or Enter turns the chosen card to the front and opens it into a
   short report (`TransferReport`).

   On phones and touch screens the drum lies on its side (site.css sets --flat: 1), so its cards pass
   sideways: a sideways swipe turns it one card at a time and a vertical swipe always scrolls the page.
   Site.css also gives that drum a smaller radius (--r), so the neighbouring cards show at the edges.

   Only the drum listens: wheel and drag over it, arrow keys while it has focus. The page keeps its own
   scroll everywhere else. The angle chases a target through a critically damped spring (no overshoot;
   only the sideways drum settles on a card), and the frame loop runs only while the drum is moving. */

const STEP = 30;
const PERSPECTIVE = 151;
/** Where the drum comes to rest: card 1 in front, leaning a little past centre on the upright drum. */
const LEAN = 4.35;
const REST = STEP + LEAN;
const OMEGA = 8.5;
/** One card of wheel travel at k = 1: the screen distance between neighbouring cards. */
const PX_PER_CARD = 329;
const PX_PER_CARD_FLAT = 288;

/** Turn by `deg` about whichever axis the stylesheet picked: --up is 1 for the upright drum, --flat for the sideways one. */
const turn = (deg: number) => `rotateX(calc(var(--up) * ${deg}deg)) rotateY(calc(var(--flat) * ${-deg}deg))`;

export function Drum() {
  const stage = useRef<HTMLDivElement>(null);
  const rot = useRef<HTMLOListElement>(null);
  const faces = useRef<(HTMLElement | null)[]>([]);
  const backs = useRef<(HTMLElement | null)[]>([]);
  const [open, setOpen] = useState<number | null>(null);

  useEffect(() => {
    const el = stage.current;
    const spin = rot.current;
    if (!el || !spin) return;
    const reduced = typeof window.matchMedia === "function" && window.matchMedia("(prefers-reduced-motion: reduce)").matches;

    let k = 1;
    let flat = false;
    /** The front card's angle past dead centre: none on the sideways drum, so both neighbours show. */
    let lean = LEAN;
    let angle = reduced ? REST : REST - 60;
    let target = REST;
    let vel = 0;
    let raf = 0;
    let last = 0;
    let drawn = NaN;

    function draw() {
      if (angle === drawn) return;
      drawn = angle;
      spin!.style.transform = `translateZ(calc(var(--r) * -1em)) ${turn(angle)}`;
      // Cards further round the drum dim a little, so the front one reads first.
      for (let i = 0; i < TRANSFERS.length; i++) {
        const c = Math.cos(((angle - STEP * i) * Math.PI) / 180);
        const f = faces.current[i];
        const b = backs.current[i];
        if (f) f.style.opacity = c > 0 ? String(0.28 + 0.72 * c * c) : "0";
        if (b) b.style.opacity = c < 0 ? String(0.18 + 0.3 * -c) : "0";
      }
    }

    function tick(now: number) {
      const dt = Math.min(0.064, (now - last) / 1000 || 0.016);
      last = now;
      if (reduced) {
        angle = target;
        vel = 0;
      } else {
        // Semi-implicit Euler in steps of at most 4 ms.
        let left = dt;
        while (left > 0) {
          const h = Math.min(0.004, left);
          vel += (OMEGA * OMEGA * (target - angle) - 2 * OMEGA * vel) * h;
          angle += vel * h;
          left -= h;
        }
        if (Math.abs(target - angle) < 0.0005 && Math.abs(vel) < 0.01) {
          angle = target;
          vel = 0;
        }
      }
      draw();
      raf = angle !== target || vel !== 0 ? requestAnimationFrame(tick) : 0;
    }

    function wake() {
      if (raf) return;
      last = performance.now();
      raf = requestAnimationFrame(tick);
    }

    function readAxis() {
      flat = getComputedStyle(el!).getPropertyValue("--flat").trim() === "1";
      lean = flat ? 0 : LEAN;
    }

    function size() {
      readAxis();
      const w = el!.clientWidth;
      const h = el!.clientHeight;
      if (!w || !h) return;
      // Sideways: the front card takes 72% of the width, which leaves its neighbours in sight.
      k = flat
        ? Math.max(0.45, Math.min((h - 48) / 282, (w * 0.72) / 282, 1.2))
        : Math.max(0.45, Math.min(h / 900, (w * 0.66) / 282));
      el!.style.setProperty("--k", String(k));
    }

    const degPerPx = () => STEP / ((flat ? PX_PER_CARD_FLAT : PX_PER_CARD) * k);

    /** Turn card i to the front (the nearest way round) and open its report. */
    function choose(i: number) {
      const front = STEP * i + lean;
      target = front + 360 * Math.round((angle - front) / 360);
      wake();
      setOpen(i);
    }
    /** The card nearest the front at the current angle. */
    const frontIndex = () => (((Math.round((angle - lean) / STEP) % 12) + 12) % 12);

    function onWheel(e: WheelEvent) {
      // The sideways drum takes only a sideways wheel (a trackpad swipe).
      if (flat && Math.abs(e.deltaX) <= Math.abs(e.deltaY)) return;
      // Only the wheel over the front card turns the drum; above and below it the page scrolls, so a
      // visitor scrolling with the pointer on the right half still reaches the next section.
      const box = el!.getBoundingClientRect();
      const half = 160 * k;
      if (Math.abs(e.clientY - (box.top + box.height / 2)) > half || Math.abs(e.clientX - (box.left + box.width / 2)) > half) return;
      e.preventDefault();
      const unit = e.deltaMode === 1 ? 16 : e.deltaMode === 2 ? window.innerHeight : 1;
      target += (flat ? e.deltaX : e.deltaY) * unit * degPerPx();
      wake();
    }

    function onKey(e: KeyboardEvent) {
      if (e.key === "Enter") {
        e.preventDefault();
        choose(frontIndex());
        return;
      }
      const fwd = e.key === "ArrowDown" || e.key === "ArrowRight" || e.key === "PageDown" || e.key === " ";
      const back = e.key === "ArrowUp" || e.key === "ArrowLeft" || e.key === "PageUp";
      if (!fwd && !back) return;
      e.preventDefault();
      target += fwd ? STEP : -STEP;
      wake();
    }

    // Drag: the upright drum turns with a vertical drag, the sideways one with a sideways drag. Touch is
    // always sideways: the browser keeps vertical swipes for the page (touch-action: pan-y) and sends
    // pointercancel when it takes one.
    let drag: { id: number; across: boolean; x: number; y: number; sx: number; sy: number; from: number; t: number; v: number } | null = null;

    /** The card a finished press landed on, opened by the click that follows it. Opening on pointerup
        instead lets a phone's click land on the new report, closing it or following a link in it. */
    let pressed = -1;
    function onClick() {
      if (pressed >= 0) choose(pressed);
      pressed = -1;
    }

    /** The angle that brings a card to the front after a sideways swipe: where the throw would end, but
        at least one card on when the swipe clearly moved, so a short slow swipe is not undone. */
    function settle(from: number, thrown: number) {
      const at = (a: number) => Math.round((a - lean) / STEP);
      const moved = angle - from;
      let n = at(thrown);
      if (n === at(from) && Math.abs(moved) > STEP * 0.12) n += Math.sign(moved);
      return lean + STEP * n;
    }

    function onDown(e: PointerEvent) {
      if (e.button !== 0 || drag) return;
      readAxis();
      pressed = -1;
      drag = { id: e.pointerId, across: flat || e.pointerType === "touch", from: angle, x: e.clientX, y: e.clientY, sx: e.clientX, sy: e.clientY, t: performance.now(), v: 0 };
      target = angle;
      vel = 0;
      el!.setPointerCapture?.(e.pointerId);
      el!.classList.add("is-dragging");
    }
    function onMove(e: PointerEvent) {
      if (!drag || e.pointerId !== drag.id) return;
      const d = drag.across ? e.clientX - drag.x : e.clientY - drag.y;
      const now = performance.now();
      const step = -d * degPerPx();
      const dt = Math.max(1, now - drag.t) / 1000;
      drag.v = 0.7 * (step / dt) + 0.3 * drag.v;
      drag.x = e.clientX;
      drag.y = e.clientY;
      drag.t = now;
      angle += step;
      target = angle;
      if (raf) {
        cancelAnimationFrame(raf);
        raf = 0;
      }
      draw();
    }
    function onUp(e: PointerEvent) {
      if (!drag || e.pointerId !== drag.id) return;
      // A press that barely moved is a click: open the card under the pointer, if its face is showing.
      if (e.type === "pointerup" && Math.hypot(e.clientX - drag.sx, e.clientY - drag.sy) < (e.pointerType === "touch" ? 10 : 6)) {
        const hit = document.elementFromPoint(e.clientX, e.clientY)?.closest<HTMLElement>(".dc");
        pressed = hit ? faces.current.indexOf(hit) : -1;
        if (flat) target = settle(angle, angle);
        drag = null;
        el!.classList.remove("is-dragging");
        wake();
        return;
      }
      // A cancelled press is the page starting to scroll: no throw, back to the card it was on.
      const cancelled = e.type === "pointercancel";
      const recent = performance.now() - drag.t < 90;
      vel = recent && !reduced && !cancelled ? drag.v : 0;
      const thrown = angle + (vel * 2) / OMEGA;
      target = !flat ? thrown : cancelled ? settle(drag.from, drag.from) : settle(drag.from, thrown);
      drag = null;
      el!.classList.remove("is-dragging");
      wake();
    }

    size();
    target = STEP + lean;
    if (reduced) angle = target;
    draw();
    wake();
    const ro = typeof ResizeObserver === "function" ? new ResizeObserver(size) : null;
    ro?.observe(el);
    el.addEventListener("wheel", onWheel, { passive: false });
    el.addEventListener("keydown", onKey);
    el.addEventListener("pointerdown", onDown);
    el.addEventListener("pointermove", onMove);
    el.addEventListener("pointerup", onUp);
    el.addEventListener("pointercancel", onUp);
    el.addEventListener("click", onClick);
    return () => {
      cancelAnimationFrame(raf);
      ro?.disconnect();
      el.removeEventListener("wheel", onWheel);
      el.removeEventListener("keydown", onKey);
      el.removeEventListener("pointerdown", onDown);
      el.removeEventListener("pointermove", onMove);
      el.removeEventListener("pointerup", onUp);
      el.removeEventListener("pointercancel", onUp);
      el.removeEventListener("click", onClick);
    };
  }, []);

  return (
    <div
      ref={stage}
      className="drum"
      tabIndex={0}
      role="region"
      aria-roledescription="carousel"
      aria-label="Twelve transfers from the synthetic dataset, with the model's score. Use the arrow keys to turn and Enter to open a card."
    >
      <div className="drum-axis" style={{ perspective: `${PERSPECTIVE}em` }}>
        <ol className="drum-rot" ref={rot}>
          {TRANSFERS.map((t, i) => (
            <li key={t.id} className="drum-card" style={{ transform: `${turn(-STEP * i)} translateZ(calc(var(--r) * 1em))` }}>
              <article
                ref={(n) => { faces.current[i] = n; }}
                className={t.laundering ? "dc dc-hot" : "dc"}
                aria-label={`${rupees(t.amount)} by ${t.format}, ${t.from} to ${t.to}, score ${t.score.toFixed(4)}`}
              >
                <header className="dc-top">
                  <span className="dc-format">{t.format}</span>
                  <time className="mono">{when(t.at)}</time>
                </header>
                <p className="dc-amt">{rupees(t.amount)}</p>
                <p className="dc-route mono">
                  <span>{t.from}</span>
                  <svg viewBox="0 0 24 8" aria-hidden="true"><path d="M0 4h21M18 1l3 3-3 3" /></svg>
                  <span>{t.to}</span>
                </p>
                <footer className="dc-foot">
                  <div className="dc-score">
                    <span>Model score</span>
                    <b className="mono">{t.score.toFixed(4)}</b>
                  </div>
                  <span className="dc-meter" aria-hidden="true">
                    <i style={{ "--s": Math.max(0.02, t.score) } as CSSProperties} />
                  </span>
                  <span className="dc-label">
                    <span className="s-dot" aria-hidden="true" />
                    {t.laundering ? "Labelled laundering" : "Labelled normal"}
                  </span>
                </footer>
              </article>
              <div ref={(n) => { backs.current[i] = n; }} className="dc-back" aria-hidden="true" />
            </li>
          ))}
        </ol>
      </div>
      {open !== null && createPortal(
        <TransferReport
          key={open}
          transfer={TRANSFERS[open]}
          onClose={() => {
            setOpen(null);
            // After the dialog has closed and handed focus back, put it on the drum the visitor came from.
            requestAnimationFrame(() => stage.current?.focus({ preventScroll: true }));
          }}
        />,
        document.querySelector(".site") ?? document.body,
      )}
    </div>
  );
}
