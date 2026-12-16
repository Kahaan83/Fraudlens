import { useEffect, useState } from "react";

import { api, ApiError } from "./api";

export function errorText(e: unknown) {
  return e instanceof ApiError ? e.detail : "Could not reach the FraudLens API.";
}

type State<T> = { key: string; data: T | null; error: string | null };

/** GET one path; `data` is null while loading or after an error. `set` replaces the data after a write. */
export function useResource<T>(path: string) {
  const [attempt, setAttempt] = useState(0);
  const [state, setState] = useState<State<T> | null>(null);
  const key = `${path}#${attempt}`;

  useEffect(() => {
    let live = true;
    api.get<T>(path).then(
      (data) => live && setState({ key, data, error: null }),
      (e: unknown) => live && setState({ key, data: null, error: errorText(e) }),
    );
    return () => { live = false; };
  }, [path, key]);

  const current = state?.key === key ? state : null;
  return {
    loading: current === null,
    data: current?.data ?? null,
    error: current?.error ?? null,
    reload: () => setAttempt((a) => a + 1),
    set: (data: T) => setState({ key, data, error: null }),
  };
}
