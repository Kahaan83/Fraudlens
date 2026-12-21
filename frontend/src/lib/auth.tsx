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

/** How long to wait for GET /users/me before calling the API unreachable. The public site runs on
 *  Vercel with no API behind it, and a visitor left signed in from the booth must not wait forever. */
const ME_TIMEOUT_MS = 8000;

function withTimeout<T>(promise: Promise<T>, ms: number): Promise<T> {
  return new Promise((resolve, reject) => {
    const timer = setTimeout(() => reject(new Error("The FraudLens API did not answer in time.")), ms);
    promise.then(
      (value) => { clearTimeout(timer); resolve(value); },
      (err: unknown) => { clearTimeout(timer); reject(err); },
    );
  });
}

async function loadState(): Promise<AuthState> {
  if (!(await getAccessToken())) return { status: "signed-out" };
  try {
    return { status: "ready", me: await withTimeout(api.get<Me>("/users/me"), ME_TIMEOUT_MS) };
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
