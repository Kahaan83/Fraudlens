import { Component, lazy, Suspense, useEffect, useRef, useState, type ReactNode } from "react";

import { beatAt, canRender3D, stepsLit, type Beat } from "./render3d";
import { BEATS, ILLUSTRATIVE, money, STORY } from "./story";
import { StoryStills } from "./StoryStills";

// three.js loads only when the live scene will actually run.
const Scene = lazy(() => import("./Scene"));

/** A scene that fails to load or to start (a lost chunk, a WebGL error) falls back to the stills,
 *  never to a blank page. */
class SceneBoundary extends Component<{ onError: () => void; children: ReactNode }, { failed: boolean }> {
  state = { failed: false };
  static getDerivedStateFromError() {
    return { failed: true };
  }
  componentDidCatch() {
    this.props.onError();
  }
  render() {
    return this.state.failed ? null : this.props.children;
  }
}

/** What this browser can do. Safe in jsdom: no WebGL there, so the stills show. */
function detect() {
  const media = (q: string) => (typeof window.matchMedia === "function" ? window.matchMedia(q).matches : false);
  let webgl = false;
  if (typeof WebGLRenderingContext !== "undefined") {
    try {
      const c = document.createElement("canvas");
      const gl = c.getContext("webgl2") || c.getContext("webgl");
      webgl = !!gl;
      // Release the probe context at once: browsers cap live WebGL contexts per page.
      gl?.getExtension("WEBGL_lose_context")?.loseContext();
    } catch {
      webgl = false;
    }
  }
  const memory = (navigator as Navigator & { deviceMemory?: number }).deviceMemory;
  return {
    can3D: canRender3D({ webgl, reducedMotion: media("(prefers-reduced-motion: reduce)"), deviceMemoryGb: memory }),
    phone: media("(max-width: 760px)"),
  };
}

/** `?still=0..3` freezes the scene full-window at one beat: how the fallback stills are captured. */
const STILL_AT = [0.2, 0.47, 0.7, 1];
function stillBeat(): Beat | null {
  if (!import.meta.env.DEV) return null; // a capture tool for development; production never freezes the scene
  const raw = new URLSearchParams(window.location.search).get("still");
  const n = Number(raw);
  return raw !== null && raw !== "" && Number.isInteger(n) && n >= 0 && n <= 3 ? (n as Beat) : null;
}

const SECONDS = STORY.steps.map((s) => s.seconds);

/** `intro` is the page's headline: it opens the story's first screen, live or in stills. */
export function ScrollStory({ intro }: { intro?: ReactNode }) {
  const [env] = useState(detect);
  const [lost, setLost] = useState(false);
  const [still] = useState(stillBeat);
  if (!env.can3D || lost) return <StoryStills intro={intro} />;
  if (still !== null) return <StillFrame beat={still} phone={env.phone} onLost={() => setLost(true)} />;
  return <LiveStory intro={intro} phone={env.phone} onLost={() => setLost(true)} />;
}

function StillFrame({ beat, phone, onLost }: { beat: Beat; phone: boolean; onLost: () => void }) {
  const progress = useRef(STILL_AT[beat]);
  return (
    <div className="story-still-capture" data-still={beat}>
      <SceneBoundary onError={onLost}>
        <Suspense fallback={null}>
          <Scene progress={progress} active phone={phone} frozen onContextLost={onLost} />
        </Suspense>
      </SceneBoundary>
    </div>
  );
}

function LiveStory({ intro, phone, onLost }: { intro?: ReactNode; phone: boolean; onLost: () => void }) {
  const section = useRef<HTMLElement>(null);
  const progress = useRef(0);
  const [beat, setBeat] = useState<Beat>(0);
  const [lit, setLit] = useState(0);
  const [active, setActive] = useState(false);
  const failed = useRef(onLost);
  useEffect(() => {
    failed.current = onLost;
  }, [onLost]);

  // ScrollTrigger only reads how far the section has scrolled; the stage stays put with CSS sticky,
  // so the page scrolls natively and nothing outside this section is touched.
  useEffect(() => {
    const el = section.current;
    if (!el) return;
    const update = (p: number) => {
      progress.current = p;
      setBeat(beatAt(p));
      setLit(stepsLit(p, SECONDS));
    };
    let kill = () => {};
    let live = true;
    // gsap, like three, loads only on the live path.
    // If it cannot load, the story could not follow the scroll: show the stills instead.
    Promise.all([import("gsap"), import("gsap/ScrollTrigger")])
      .then(([{ gsap }, { ScrollTrigger }]) => {
        if (!live) return;
        gsap.registerPlugin(ScrollTrigger);
        const trigger = ScrollTrigger.create({
          trigger: el,
          start: "top top",
          end: "bottom bottom",
          onUpdate: (self) => update(self.progress),
          onRefresh: (self) => update(self.progress),
        });
        kill = () => trigger.kill();
      })
      .catch(() => {
        if (live) failed.current();
      });
    const seen = new IntersectionObserver(([entry]) => setActive(entry.isIntersecting));
    seen.observe(el);
    return () => {
      live = false;
      kill();
      seen.disconnect();
    };
  }, []);

  const longest = Math.max(...SECONDS);
  return (
    <section ref={section} className="story" aria-label="How a case goes through FraudLens">
      <div className="story-stage">
        <div className="story-canvas" aria-hidden="true">
          <SceneBoundary onError={onLost}>
            <Suspense fallback={null}>
              <Scene progress={progress} active={active} phone={phone} onContextLost={onLost} />
            </Suspense>
          </SceneBoundary>
        </div>
        <div className="story-text">
          {/* The headline opens the first beat; after it, it stays in the page for screen readers. */}
          <div className={beat === 0 ? "story-intro" : "story-intro away"}>{intro}</div>
          <p className="story-count mono">{beat + 1} of {BEATS.length}</p>
          <ol className="story-beats">
            {BEATS.map((b, i) => (
              <li key={b.id} className={i === beat ? "on" : i < beat ? "done" : undefined} aria-current={i === beat ? "step" : undefined}>
                <h2 id={`beat-${b.id}`}>{b.title}</h2>
                <p>{b.body}</p>
              </li>
            ))}
          </ol>
          <div className="story-detail">
            {beat === 0 && (
              <dl className="story-band">
                <div><dt>Amount</dt><dd>{money(STORY.amount.value, STORY.amount.currency)}</dd></div>
                <div><dt>Hops</dt><dd>{STORY.hops}</dd></div>
                <div><dt>Score</dt><dd className="mono">{STORY.score.toFixed(4)}</dd></div>
              </dl>
            )}
            {beat === 1 && (
              <ol className="trace-steps" aria-label="Agent steps">
                {STORY.steps.map((step, j) => (
                  <li key={j} className={j < lit ? "lit" : undefined}>
                    <span className="mono">{step.tool}</span>
                    <span className="bar" aria-hidden="true"><i style={{ width: `${(step.seconds / longest) * 100}%` }} /></span>
                    <span className="mono">{step.seconds.toFixed(1)} s</span>
                  </li>
                ))}
              </ol>
            )}
            {beat === 2 && (
              <p className="story-cite">
                Case {STORY.caseNo} · <span className="mono">{STORY.account}</span> · {STORY.typology} · cited{" "}
                <span className="mono">{STORY.citations.join(", ")}</span>
              </p>
            )}
            {beat === 3 && (
              <p className="story-cite">
                The agent recommends {STORY.recommendation === "escalate" ? "escalation" : "closing the case"}. You decide.
              </p>
            )}
            {beat === 3 && (
              <p className="landing-caption">{ILLUSTRATIVE.decide}</p>
            )}
          </div>
        </div>
      </div>
    </section>
  );
}
