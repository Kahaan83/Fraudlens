import { useEffect, useRef, useState } from "react";
import { NavLink, Outlet, useLocation } from "react-router-dom";

import type { Role } from "../lib/api";
import { useAuth, useMe } from "../lib/auth";
import { currentTheme, setTheme, type Theme } from "../lib/theme";
import { useIsPhone } from "../lib/useIsPhone";

const NAV: { to: string; label: string; roles: readonly Role[] }[] = [
  { to: "/alerts", label: "Alert queue", roles: ["analyst", "admin"] },
  { to: "/str", label: "STR review", roles: ["reviewer", "admin"] },
  { to: "/holds", label: "Mule holds", roles: ["analyst", "reviewer", "admin"] },
  { to: "/evaluation", label: "Evaluation", roles: ["analyst", "reviewer", "admin"] },
  { to: "/admin", label: "Admin", roles: ["admin"] },
];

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
          <div className="brand">FraudLens</div>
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
      <nav className="rail" aria-label="Main">
        <div className="brand">FraudLens</div>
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
