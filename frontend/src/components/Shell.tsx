import { lazy, Suspense, useEffect, useRef, useState } from "react";
import { NavLink, Outlet, useLocation } from "react-router-dom";

import type { Role } from "../lib/api";
import { useAuth, useMe } from "../lib/auth";
import { currentTheme, setTheme, type Theme } from "../lib/theme";
import { useIsPhone } from "../lib/useIsPhone";
import { webglAvailable } from "../landing/site/site";

// The public site's network, drawn once behind the app in the dark theme. Lazy, so three.js stays out
// of the app's own chunks; skipped on phones and where WebGL is missing.
const NightSky = lazy(() => import("../landing/site/NightSky"));

function AppSky() {
  const [ok] = useState(() => webglAvailable());
  if (!ok) return null;
  return (
    <div className="app-sky" aria-hidden="true">
      <Suspense fallback={null}>
        <NightSky view="app" still />
      </Suspense>
    </div>
  );
}

const NAV: { to: string; label: string; roles: readonly Role[] }[] = [
  { to: "/alerts", label: "Alert queue", roles: ["analyst", "admin"] },
  { to: "/str", label: "STR review", roles: ["reviewer", "admin"] },
  { to: "/holds", label: "Mule holds", roles: ["analyst", "reviewer", "admin"] },
  { to: "/evaluation", label: "Evaluation", roles: ["analyst", "reviewer", "admin"] },
  { to: "/admin", label: "Admin", roles: ["admin"] },
];

function Brand() {
  return (
    <div className="brand">
      <svg viewBox="0 0 24 24" aria-hidden="true" className="brand-glyph">
        <circle cx="12" cy="12" r="10.5" fill="none" stroke="currentColor" strokeWidth="1.2" />
        <circle cx="7.5" cy="9" r="1.6" fill="currentColor" />
        <circle cx="16" cy="8" r="1.6" fill="currentColor" />
        <circle cx="12.5" cy="16.5" r="2.1" className="hot" />
        <path d="M7.5 9 16 8 12.5 16.5Z" fill="none" stroke="currentColor" strokeWidth="0.9" />
      </svg>
      FraudLens
    </div>
  );
}

export function Shell() {
  const me = useMe();
  const { signOut } = useAuth();
  const phone = useIsPhone();
  const [theme, setThemeState] = useState<Theme>(currentTheme);
  const location = useLocation();
  // The menu is open only for the route it was opened on, and only on a phone, so a route change
  // or a resize past 760 px closes it without an effect.
  const [openAt, setOpenAt] = useState<string | null>(null);
  if (!phone && openAt !== null) setOpenAt(null);
  const menuOpen = phone && openAt === location.key;
  const setMenuOpen = (open: boolean) => setOpenAt(open ? location.key : null);
  const menuBtn = useRef<HTMLButtonElement>(null);
  const menuPanel = useRef<HTMLDivElement>(null);
  const items = me ? NAV.filter((item) => item.roles.includes(me.role)) : [];

  function toggleTheme() {
    const next = theme === "dark" ? "light" : "dark";
    setTheme(next);
    setThemeState(next);
    setMenuOpen(false);
  }

  useEffect(() => {
    if (!menuOpen) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") { setOpenAt(null); menuBtn.current?.focus(); }
    };
    const onPointer = (e: PointerEvent) => {
      const target = e.target as Node;
      if (menuPanel.current?.contains(target) || menuBtn.current?.contains(target)) return;
      setOpenAt(null);
    };
    document.addEventListener("keydown", onKey);
    document.addEventListener("pointerdown", onPointer);
    return () => {
      document.removeEventListener("keydown", onKey);
      document.removeEventListener("pointerdown", onPointer);
    };
  }, [menuOpen]);

  if (phone) {
    return (
      <div className="shell shell-phone">
        <header className="topbar">
          <Brand />
          <button ref={menuBtn} type="button" className="rail-btn topbar-menu" aria-expanded={menuOpen} aria-controls="phone-menu"
            onClick={() => setMenuOpen(!menuOpen)}>Menu</button>
          {menuOpen && (
            <div id="phone-menu" ref={menuPanel} className="topbar-panel">
              {me && <div><strong>{me.display_name ?? me.email}</strong><span className="role">{me.role}</span></div>}
              <button type="button" className="rail-btn" onClick={toggleTheme}>{theme === "dark" ? "Light theme" : "Dark theme"}</button>
              <button type="button" className="rail-btn" onClick={signOut}>Sign out</button>
            </div>
          )}
        </header>
        <Outlet />
        <nav className="tabbar" aria-label="Main">
          {items.map((item) => <NavLink key={item.to} to={item.to}>{item.label}</NavLink>)}
        </nav>
      </div>
    );
  }

  return (
    <div className="shell">
      {theme === "dark" && <AppSky />}
      <nav className="rail" aria-label="Main">
        <Brand />
        {items.map((item) => (
          <NavLink key={item.to} to={item.to}>{item.label}</NavLink>
        ))}
        <div className="rail-foot">
          {me && <div><strong>{me.display_name ?? me.email}</strong><span className="role">{me.role}</span></div>}
          <button className="rail-btn" onClick={toggleTheme}>{theme === "dark" ? "Light theme" : "Dark theme"}</button>
          <button className="rail-btn" onClick={signOut}>Sign out</button>
        </div>
      </nav>
      <Outlet />
    </div>
  );
}
