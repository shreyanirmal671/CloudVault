import { useState, type FormEvent } from "react";
import { DEFAULT_DEV_USER } from "../auth";
import type { AuthMode } from "../config";
import { errorMessage } from "../format";
import Logo from "./Logo";

interface Props {
  authMode: AuthMode;
  notice?: string;
  onSignIn: (devUser?: string) => Promise<void>;
}

export default function LoginPage({ authMode, notice, onSignIn }: Props) {
  const [devUser, setDevUser] = useState(DEFAULT_DEV_USER);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | undefined>(notice);

  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError(undefined);
    try {
      await onSignIn(authMode === "dev" ? devUser : undefined);
    } catch (err) {
      setError(errorMessage(err));
      setBusy(false);
    }
  }

  return (
    <main id="main" className="login">
      <div className="card login-card">
        <Logo />
        <h1>Welcome to CloudVault</h1>
        <p className="muted">Upload files and share them with links that expire on their own.</p>
        {error && (
          <p className="alert alert-error" role="alert">
            {error}
          </p>
        )}
        <form onSubmit={submit} className="stack">
          {authMode === "dev" ? (
            <>
              <p className="alert alert-warning">
                Local dev mode: no password. Use different names to test that users cannot see
                each other&apos;s files.
              </p>
              <label className="field">
                <span>Dev user name</span>
                <input
                  value={devUser}
                  onChange={(e) => setDevUser(e.target.value)}
                  pattern="[A-Za-z0-9_.@\-]{1,128}"
                  title="Letters, numbers and . _ @ - only"
                  autoComplete="username"
                />
              </label>
              <button className="btn btn-primary" disabled={busy}>
                Continue as dev user
              </button>
            </>
          ) : (
            <button className="btn btn-primary" disabled={busy}>
              {busy ? "Redirecting…" : "Sign in"}
            </button>
          )}
        </form>
      </div>
    </main>
  );
}
