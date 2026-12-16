// The only module that talks to Supabase Auth. Tests replace it with vi.mock.
import { createClient, type SupabaseClient } from "@supabase/supabase-js";

const url = import.meta.env.VITE_SUPABASE_URL as string | undefined;
const anonKey = import.meta.env.VITE_SUPABASE_ANON_KEY as string | undefined;

// createClient throws on an empty URL, so an unconfigured build still loads and says why.
const client: SupabaseClient | null = url && anonKey ? createClient(url, anonKey) : null;

export const authConfigured = client !== null;

export async function getAccessToken(): Promise<string | null> {
  if (!client) return null;
  const { data } = await client.auth.getSession();
  return data.session?.access_token ?? null;
}

export async function signIn(email: string, password: string): Promise<string | null> {
  if (!client) return "Sign-in is not configured: set VITE_SUPABASE_URL and VITE_SUPABASE_ANON_KEY.";
  const { error } = await client.auth.signInWithPassword({ email, password });
  return error ? error.message : null;
}

export async function signOut(): Promise<void> {
  await client?.auth.signOut();
}

/** Calls back on every sign-in, sign-out and token refresh; returns the unsubscribe. */
export function onAuthChange(callback: () => void): () => void {
  if (!client) return () => {};
  const { data } = client.auth.onAuthStateChange(() => callback());
  return () => data.subscription.unsubscribe();
}
