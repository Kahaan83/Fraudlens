import { lazy, Suspense, useEffect, useState } from "react";
import { Link, NavLink, useLocation } from "react-router-dom";

import { LoadBoundary } from "../components/LoadBoundary";
import { Login } from "../pages/Login";
import "./site/site.css";
import { Demo } from "./site/pages/Demo";
import { Home } from "./site/pages/Home";
import { How } from "./site/pages/How";
import { Team } from "./site/pages/Team";
import { Trust } from "./site/pages/Trust";
import type { SkyView } from "./site/NightSky";
import { PAGES, SITE, webglAvailable } from "./site/site";

const NightSky = lazy(() => import("./site/NightSky"));

const STILL_SKY = <div className="sky sky-still" aria-hidden="true" />;

const VIEW_BY_PATH: Record<string, Exclude<SkyView, "app">> = {
  "/": "home", "/about": "home", "/how": "how", "/demo": "demo", "/trust": "trust", "/team": "team", "/login": "login",
};

const TITLES: Record<Exclude<SkyView, "app">, string> = {
  home: "FraudLens · AML investigation agent for Indian banks",
  how: "How it works · FraudLens",
  demo: "Demo · FraudLens",
  trust: "Trust · FraudLens",
  team: "Team · FraudLens",
  login: "Sign in · FraudLens",
};

function useSkyEnabled() {
  const [on] = useState(() => {
    const memory = (navigator as Navigator & { deviceMemory?: number }).deviceMemory;
    return webglAvailable() && (memory === undefined || memory >= 2);
  });
  return on;
}

export default function Landing() {
  const { pathname } = useLocation();
  const view = VIEW_BY_PATH[pathname] ?? "home";
  const sky = useSkyEnabled();
  // The menu is open for the page it was opened on, so moving to another page closes it.
  const [menuPath, setMenuPath] = useState<string | null>(null);
  const menu = menuPath === pathname;

  useEffect(() => {
    document.title = TITLES[view];
    document.documentElement.classList.add("site-root");
    return () => {
      // Leaving the public site (signing in): the app has no page titles of its own yet.
      document.title = "FraudLens";
      document.documentElement.classList.remove("site-root");
      document.documentElement.style.background = "";
    };
  }, [view]);

  useEffect(() => {
    // Instant: the site's `scroll-behavior: smooth` is for in-page anchors, not for a new page.
    window.scrollTo({ top: 0, behavior: "instant" });
  }, [pathname]);

  const page =
    view === "how" ? <How /> :
    view === "demo" ? <Demo /> :
    view === "trust" ? <Trust /> :
    view === "team" ? <Team /> :
    view === "login" ? <Login /> :
    <Home />;

  return (
    <div className={`site view-${view}`}>
      <a className="skip" href="#content">Skip to content</a>
      <div className="sky-wrap">
        {sky ? (
          <LoadBoundary fallback={STILL_SKY}>
            <Suspense fallback={STILL_SKY}>
              <NightSky view={view} />
            </Suspense>
          </LoadBoundary>
        ) : STILL_SKY}
        <div className="sky-glow" aria-hidden="true" />
        <div className="sky-veil" aria-hidden="true" />
        <div className="sky-grain" aria-hidden="true" />
      </div>

      <header className="nav">
        <div className="wrap nav-row">
          <Link to="/" className="mark" aria-label="FraudLens home">
            <svg viewBox="0 0 24 24" aria-hidden="true" className="mark-glyph">
              <circle cx="12" cy="12" r="10.5" fill="none" stroke="currentColor" strokeWidth="1.2" />
              <circle cx="7.5" cy="9" r="1.6" fill="currentColor" />
              <circle cx="16" cy="8" r="1.6" fill="currentColor" />
              <circle cx="12.5" cy="16.5" r="2.1" className="mark-hot" />
              <path d="M7.5 9 16 8 12.5 16.5Z" fill="none" stroke="currentColor" strokeWidth="0.9" />
            </svg>
            <span>FraudLens</span>
          </Link>
          <nav aria-label="Pages" className={menu ? "nav-links open" : "nav-links"}>
            {PAGES.map((p) => (
              <NavLink key={p.path} to={p.path} className="nav-link">{p.label}</NavLink>
            ))}
            <NavLink to="/login" className="nav-link nav-signin">Sign in</NavLink>
          </nav>
          <div className="nav-cta">
            <Link to="/demo" className="btn-site btn-solid">Try it</Link>
            <button
              type="button"
              className="menu-btn"
              aria-expanded={menu}
              aria-controls="site-menu"
              onClick={() => setMenuPath(menu ? null : pathname)}
            >
              <span className="sr-only">{menu ? "Close menu" : "Open menu"}</span>
              <span className="menu-bars" aria-hidden="true" />
            </button>
          </div>
        </div>
        <nav id="site-menu" aria-label="Menu" className={menu ? "sheet open" : "sheet"} hidden={!menu}>
          {PAGES.map((p) => (
            <NavLink key={p.path} to={p.path} className="sheet-link">{p.label}</NavLink>
          ))}
          <NavLink to="/login" className="sheet-link">Sign in</NavLink>
        </nav>
      </header>

      <main id="content" key={pathname} className="s-page">
        {page}
      </main>

      <footer className="foot">
        <div className="wrap foot-row">
          <p>
            <strong>{SITE.team}</strong> · Booth {SITE.booth} · {SITE.course}
          </p>
          <p className="foot-fine">
            All data shown is synthetic (IBM AML HI-Small). FraudLens is a student prototype, not a certified
            product, and nothing on this site is financial advice.
          </p>
          <p className="foot-links">
            <a href={SITE.repo} target="_blank" rel="noreferrer">Code on GitHub</a>
            <a href={SITE.slides} target="_blank" rel="noreferrer">Slides (PDF)</a>
            <a href={`mailto:${SITE.email}`}>{SITE.email}</a>
          </p>
        </div>
      </footer>
    </div>
  );
}
