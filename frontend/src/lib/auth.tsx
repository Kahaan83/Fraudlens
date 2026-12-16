import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from "react";

import { api, ApiError, type Me } from "./api";
import { getAccessToken, onAuthChange, signOut as supabaseSignOut } from "./supabase";

export type AuthState =
  | { status: "loading" }
  | { status: "signed-out" }
  /** Signed in to Supabase, but no FraudLens account (GET /users/me answered 403). */
  | { status: "no-account" }
  | { status: "error"; message: string }
  | { status: "ready"; me: Me };

interface AuthContextValue {
  state: AuthState;
  signOut: () => Promise<void>;
}

const AuthContext = createContext<AuthContextValue | null>(null);

async function loadState(): Promise<AuthState> {
  if (!(await getAccessToken())) return { status: "signed-out" };
  try {
    return { status: "ready", me: await api.get<Me>("/users/me") };
  } catch (err) {
    if (err instanceof ApiError && err.status === 401) return { status: "signed-out" };
    if (err instanceof ApiError && err.status === 403) return { status: "no-account" };
    return { status: "error", message: err instanceof Error ? err.message : String(err) };
  }
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const [state, setState] = useState<AuthState>({ status: "loading" });

  useEffect(() => {
    let live = true;
    const refresh = () => {
      loadState().then((next) => {
        if (live) setState(next);
      });
    };
    refresh();
    const unsubscribe = onAuthChange(refresh);
    return () => {
      live = false;
      unsubscribe();
    };
  }, []);

  const signOut = useCallback(async () => {
    await supabaseSignOut();
    setState({ status: "signed-out" });
  }, []);

  return <AuthContext.Provider value={{ state, signOut }}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthContextValue {
  const value = useContext(AuthContext);
  if (!value) throw new Error("useAuth needs an <AuthProvider>");
  return value;
}

/** The signed-in user ({id, email, role}) from GET /users/me, or null until there is one. */
export function useMe(): Me | null {
  const { state } = useAuth();
  return state.status === "ready" ? state.me : null;
}
