import { useEffect, useRef, useState } from "react";
import { NavLink, Outlet } from "react-router-dom";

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
  const [menuOpen, setMenuOpen] = useState(false);
  const menuBtn = useRef<HTMLButtonElement>(null);
  const items = me ? NAV.filter((item) => item.roles.includes(me.role)) : [];

  function toggleTheme() {
    const next = theme === "dark" ? "light" : "dark";
    setTheme(next);
    setThemeState(next);
  }

  useEffect(() => {
    if (!menuOpen) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") { setMenuOpen(false); menuBtn.current?.focus(); }
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [menuOpen]);

  if (phone) {
    return (
      <div className="shell shell-phone">
        <header className="topbar">
          <div className="brand">FraudLens</div>
          <button ref={menuBtn} type="button" className="rail-btn topbar-menu" aria-expanded={menuOpen} aria-controls="phone-menu"
            onClick={() => setMenuOpen((o) => !o)}>Menu</button>
          {menuOpen && (
            <div id="phone-menu" className="topbar-panel">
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
