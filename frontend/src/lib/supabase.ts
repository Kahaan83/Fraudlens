// The only module that talks to Supabase Auth. Tests replace it with vi.mock.
//
// supabase-js is loaded on demand, not in the entry chunk: the public pages are what most visitors
// see, and a visitor who has never signed in on this browser has no session for it to read. It loads
// when there is a stored session to read, or when someone signs in.
import type { SupabaseClient } from "@supabase/supabase-js";

const url = import.meta.env.VITE_SUPABASE_URL as string | undefined;
const anonKey = import.meta.env.VITE_SUPABASE_ANON_KEY as string | undefined;

// createClient throws on an empty URL, so an unconfigured build still loads and says why.
export const authConfigured = Boolean(url && anonKey);

let clientPromise: Promise<SupabaseClient> | null = null;
const listeners = new Set<() => void>();

function client(): Promise<SupabaseClient> {
  clientPromise ??= import("@supabase/supabase-js").then(({ createClient }) => {
    const c = createClient(url!, anonKey!);
    c.auth.onAuthStateChange(() => listeners.forEach((l) => l()));
    return c;
  });
  return clientPromise;
}

/** True when supabase-js has left a session in this browser's storage (`sb-<project>-auth-token`). */
function hasStoredSession(): boolean {
  try {
    for (let i = 0; i < localStorage.length; i++) {
      if (/^sb-.+-auth-token$/.test(localStorage.key(i) ?? "")) return true;
    }
    return false;
  } catch {
    return true; // Storage blocked: let the client decide.
  }
}

export async function getAccessToken(): Promise<string | null> {
  if (!authConfigured) return null;
  if (!clientPromise && !hasStoredSession()) return null;
  const { data } = await (await client()).auth.getSession();
  return data.session?.access_token ?? null;
}

export async function signIn(email: string, password: string): Promise<string | null> {
  if (!authConfigured) return "Sign-in is not configured: set VITE_SUPABASE_URL and VITE_SUPABASE_ANON_KEY.";
  const { error } = await (await client()).auth.signInWithPassword({ email, password });
  return error ? error.message : null;
}

export async function signOut(): Promise<void> {
  if (!authConfigured || (!clientPromise && !hasStoredSession())) return;
  await (await client()).auth.signOut();
}

/** Calls back on every sign-in, sign-out and token refresh; returns the unsubscribe. */
export function onAuthChange(callback: () => void): () => void {
  listeners.add(callback);
  return () => {
    listeners.delete(callback);
  };
}
