import { useEffect, useMemo, useState } from "react";
import { createAuth, type AuthClient, type Session } from "./auth";
import { loadConfig, type AppConfig } from "./config";
import { errorMessage } from "./format";
import LoginPage from "./components/LoginPage";
import Vault from "./components/Vault";

type State =
  | { phase: "loading" }
  | { phase: "error"; message: string }
  | { phase: "ready"; config: AppConfig; auth: AuthClient; session: Session | null; notice?: string };

export default function App() {
  const [state, setState] = useState<State>({ phase: "loading" });

  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const config = await loadConfig();
        const auth = createAuth(config);
        let session: Session | null = null;
        let notice: string | undefined;
        try {
          session = await auth.restore();
        } catch (error) {
          notice = errorMessage(error);
        }
        if (!cancelled) setState({ phase: "ready", config, auth, session, notice });
      } catch (error) {
        if (!cancelled) setState({ phase: "error", message: errorMessage(error) });
      }
    })();
    return () => {
      cancelled = true;
    };
  }, []);

  const content = useMemo(() => {
    switch (state.phase) {
      case "loading":
        return <p className="centered muted" role="status">Loading…</p>;
      case "error":
        return (
          <p className="centered alert alert-error" role="alert">
            {state.message}
          </p>
        );
      case "ready": {
        const setSession = (session: Session | null, notice?: string) =>
          setState({ ...state, session, notice });
        if (!state.session) {
          return (
            <LoginPage
              authMode={state.config.authMode}
              notice={state.notice}
              onSignIn={async (devUser) => setSession(await state.auth.signIn(devUser))}
            />
          );
        }
        const session = state.session;
        return (
          <Vault
            apiBaseUrl={state.config.apiBaseUrl}
            session={session}
            onSignOut={async () => {
              await session.signOut();
              setSession(null);
            }}
            onSessionExpired={(message) => setSession(null, message)}
          />
        );
      }
    }
  }, [state]);

  return (
    <div className="app">
      <a className="skip-link" href="#main">
        Skip to content
      </a>
      {content}
    </div>
  );
}
