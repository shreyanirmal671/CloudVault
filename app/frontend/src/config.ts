// Runtime settings come from /config.json, so one build works locally and on S3 + CloudFront.

export type AuthMode = "dev" | "cognito";

export interface AppConfig {
  /** Base URL of the API, without a trailing slash. Empty = same origin. */
  apiBaseUrl: string;
  authMode: AuthMode;
  /** Cognito Hosted UI domain, e.g. https://cloudvault-dev.auth.ap-south-1.amazoncognito.com */
  cognitoDomain: string;
  cognitoClientId: string;
  /** Where Cognito sends the user back to; defaults to this page's origin. */
  redirectUri: string;
  cognitoScopes: string;
}

export async function loadConfig(): Promise<AppConfig> {
  const response = await fetch("/config.json", { cache: "no-store" });
  if (!response.ok) {
    throw new Error(`Could not load /config.json (HTTP ${response.status})`);
  }
  const raw = (await response.json()) as Partial<AppConfig>;
  const authMode: AuthMode = raw.authMode === "cognito" ? "cognito" : "dev";
  const config: AppConfig = {
    apiBaseUrl: (raw.apiBaseUrl ?? "").replace(/\/+$/, ""),
    authMode,
    cognitoDomain: (raw.cognitoDomain ?? "").replace(/\/+$/, ""),
    cognitoClientId: raw.cognitoClientId ?? "",
    redirectUri: raw.redirectUri || `${window.location.origin}/`,
    cognitoScopes: raw.cognitoScopes || "openid email",
  };
  if (authMode === "cognito" && (!config.cognitoDomain || !config.cognitoClientId)) {
    throw new Error("config.json: cognitoDomain and cognitoClientId are required for Cognito");
  }
  return config;
}
