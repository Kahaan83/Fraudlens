import type { ReactNode } from "react";
import { Navigate, useLocation } from "react-router-dom";

import type { Role } from "../lib/api";
import { useAuth } from "../lib/auth";
import { roleHome } from "../lib/roles";
import { StatusScreen } from "./StatusScreen";

/** Renders children only for the given roles; anyone else goes to their own home page. */
export function RequireRole({ roles, children }: { roles: readonly Role[]; children: ReactNode }) {
  const { state } = useAuth();
  const location = useLocation();

  if (state.status === "loading") return <StatusScreen title="Loading" />;
  if (state.status !== "ready") return <Navigate to="/login" replace state={{ from: location }} />;
  if (!roles.includes(state.me.role)) return <Navigate to={roleHome(state.me.role)} replace />;
  return <>{children}</>;
}
