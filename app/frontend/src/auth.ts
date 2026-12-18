// Login: a dev user name locally, or the Cognito Hosted UI (authorization code + PKCE).

import { UserManager, WebStorageStateStore } from "oidc-client-ts";
import type { AppConfig } from "./config";

export interface Session {
  /** Shown in the header. */
  label: string;
  /** Headers to send with every API request. */
  authHeaders(): Promise<Record<string, string>>;
  signOut(): Promise<void>;
}

export interface AuthClient {
  /** The current session, finishing a Cognito redirect if there is one. */
  restore(): Promise<Session | null>;
  signIn(devUser?: string): Promise<Session | null>;
}

export class SessionExpiredError extends Error {
  constructor() {
    super("Your session has expired. Please sign in again.");
  }
}

const DEV_USER_KEY = "cloudvault.devUser";
export const DEFAULT_DEV_USER = "dev-user";

class DevAuth implements AuthClient {
  async restore(): Promise<Session | null> {
    const user = localStorage.getItem(DEV_USER_KEY);
    return user ? this.session(user) : null;
  }

  async signIn(devUser = DEFAULT_DEV_USER): Promise<Session> {
    const user = devUser.trim() || DEFAULT_DEV_USER;
    localStorage.setItem(DEV_USER_KEY, user);
    return this.session(user);
  }

  private session(user: string): Session {
    return {
      label: `${user} (dev)`,
      authHeaders: async () => ({ "X-Dev-User": user }),
      signOut: async () => localStorage.removeItem(DEV_USER_KEY),
    };
  }
}

class CognitoAuth implements AuthClient {
  private readonly manager: UserManager;

  constructor(private readonly config: AppConfig) {
    const domain = config.cognitoDomain;
    this.manager = new UserManager({
      authority: domain,
      client_id: config.cognitoClientId,
      redirect_uri: config.redirectUri,
      post_logout_redirect_uri: config.redirectUri,
      response_type: "code", // PKCE is always used for the code flow
      scope: config.cognitoScopes,
      userStore: new WebStorageStateStore({ store: window.sessionStorage }),
      automaticSilentRenew: false,
      // The Hosted UI has no discovery document of its own; give the endpoints directly.
      metadata: {
        issuer: domain,
        authorization_endpoint: `${domain}/oauth2/authorize`,
        token_endpoint: `${domain}/oauth2/token`,
        userinfo_endpoint: `${domain}/oauth2/userInfo`,
        revocation_endpoint: `${domain}/oauth2/revoke`,
      },
    });
  }

  async restore(): Promise<Session | null> {
    const params = new URLSearchParams(window.location.search);
    if (params.has("code") && params.has("state")) {
      await this.manager.signinRedirectCallback();
      window.history.replaceState({}, document.title, window.location.pathname);
    } else if (params.has("error")) {
      window.history.replaceState({}, document.title, window.location.pathname);
      throw new Error(params.get("error_description") ?? "Sign-in failed");
    }
    const user = await this.manager.getUser();
    return user ? this.session(user.profile.email ?? "signed in") : null;
  }

  async signIn(): Promise<null> {
    await this.manager.signinRedirect();
    return null; // the browser is leaving the page
  }

  private session(label: string): Session {
    return {
      label,
      authHeaders: async () => {
        let user = await this.manager.getUser();
        if (!user || user.expired) {
          // Uses the refresh token from the code flow; no iframe needed.
          user = await this.manager.signinSilent().catch(() => null);
        }
        if (!user) throw new SessionExpiredError();
        return { Authorization: `Bearer ${user.access_token}` };
      },
      signOut: async () => {
        await this.manager.removeUser();
        // Cognito's logout endpoint uses client_id + logout_uri, not the OIDC standard.
        const url = new URL(`${this.config.cognitoDomain}/logout`);
        url.searchParams.set("client_id", this.config.cognitoClientId);
        url.searchParams.set("logout_uri", this.config.redirectUri);
        window.location.assign(url.toString());
      },
    };
  }
}

export function createAuth(config: AppConfig): AuthClient {
  return config.authMode === "cognito" ? new CognitoAuth(config) : new DevAuth();
}
