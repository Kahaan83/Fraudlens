import { useState, type FormEvent } from "react";
import { Navigate, useLocation } from "react-router-dom";

import { StatusScreen } from "../components/StatusScreen";
import { useAuth } from "../lib/auth";
import { roleHome } from "../lib/roles";
import { signIn } from "../lib/supabase";

export function Login() {
  const { state, signOut } = useAuth();
  const location = useLocation();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  if (state.status === "loading") return <StatusScreen title="Loading" />;
  if (state.status === "ready") {
    const from = (location.state as { from?: { pathname: string } } | null)?.from?.pathname;
    return <Navigate to={from ?? roleHome(state.me.role)} replace />;
  }
  if (state.status === "no-account") {
    return (
      <StatusScreen title="No FraudLens account">
        <p>You are signed in, but this email has no FraudLens role. Ask an admin to add you.</p>
        <button className="btn" onClick={signOut}>Sign out</button>
      </StatusScreen>
    );
  }

  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError(await signIn(email, password));
    setBusy(false);
  }

  return (
    <main className="login">
      <div className="login-card">
        <div className="login-band">
          <div className="brand">FraudLens</div>
          <p>Anti-money-laundering casework. The agent recommends; you decide.</p>
        </div>
        <form className="login-form" onSubmit={submit}>
          <h1>Sign in</h1>
          {state.status === "error" && <p className="form-error" role="alert">Could not reach FraudLens: {state.message}</p>}
          {error && <p className="form-error" role="alert">{error}</p>}
          <label className="field">
            <span className="label">Email</span>
            <input type="email" autoComplete="username" required value={email} onChange={(e) => setEmail(e.target.value)} />
          </label>
          <label className="field">
            <span className="label">Password</span>
            <input type="password" autoComplete="current-password" required value={password} onChange={(e) => setPassword(e.target.value)} />
          </label>
          <button className="btn btn-primary" type="submit" disabled={busy}>{busy ? "Signing in…" : "Sign in"}</button>
          <p className="login-note">Accounts are created by an admin. There is no sign-up.</p>
          <p className="login-safe">This demo runs on synthetic data. Don't enter real bank account details here.</p>
        </form>
      </div>
    </main>
  );
}
