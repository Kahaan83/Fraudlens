const createClient = vi.fn();
vi.mock("@supabase/supabase-js", () => ({ createClient }));

function fakeClient(token: string | null) {
  const listeners: (() => void)[] = [];
  return {
    auth: {
      getSession: vi.fn(async () => ({ data: { session: token ? { access_token: token } : null } })),
      signInWithPassword: vi.fn(async () => {
        listeners.forEach((l) => l());
        return { error: null };
      }),
      signOut: vi.fn(async () => ({ error: null })),
      onAuthStateChange: vi.fn((cb: () => void) => {
        listeners.push(cb);
        return { data: { subscription: { unsubscribe: vi.fn() } } };
      }),
    },
  };
}

async function load() {
  vi.resetModules();
  vi.stubEnv("VITE_SUPABASE_URL", "https://example.supabase.co");
  vi.stubEnv("VITE_SUPABASE_ANON_KEY", "anon");
  return import("./supabase");
}

beforeEach(() => {
  localStorage.clear();
  createClient.mockReset();
});
afterEach(() => vi.unstubAllEnvs());

test("a visitor with no stored session never loads supabase-js", async () => {
  const sb = await load();
  expect(await sb.getAccessToken()).toBeNull();
  await sb.signOut();
  expect(createClient).not.toHaveBeenCalled();
});

test("a stored session loads the client and returns its token", async () => {
  localStorage.setItem("sb-example-auth-token", "{}");
  createClient.mockReturnValue(fakeClient("tok"));
  const sb = await load();
  expect(await sb.getAccessToken()).toBe("tok");
  expect(createClient).toHaveBeenCalledTimes(1);
});

test("signing in loads the client once and tells auth listeners", async () => {
  createClient.mockReturnValue(fakeClient("tok"));
  const sb = await load();
  const heard = vi.fn();
  sb.onAuthChange(heard);
  expect(await sb.signIn("a@b.c", "pw")).toBeNull();
  expect(heard).toHaveBeenCalled();
  expect(await sb.getAccessToken()).toBe("tok");
  expect(createClient).toHaveBeenCalledTimes(1);
});
