import { useState } from "react";
import { NavLink, Outlet } from "react-router-dom";

import type { Role } from "../lib/api";
import { useAuth, useMe } from "../lib/auth";
import { currentTheme, setTheme, type Theme } from "../lib/theme";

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
  const [theme, setThemeState] = useState<Theme>(currentTheme);

  function toggleTheme() {
    const next = theme === "dark" ? "light" : "dark";
    setTheme(next);
    setThemeState(next);
  }

  return (
    <div className="shell">
      <nav className="rail" aria-label="Main">
        <div className="brand">FraudLens</div>
        {me && NAV.filter((item) => item.roles.includes(me.role)).map((item) => (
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
