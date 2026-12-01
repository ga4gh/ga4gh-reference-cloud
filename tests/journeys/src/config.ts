// What the suite needs to know about the deployment under test, from the environment (spec 0016). Nothing has a
// default that could point at a real deployment or hold a real account: the base URL, email and password are always
// given. In `helm test` they come from the release (the URL) and a Secret (the account).

import { existsSync, readFileSync } from "node:fs";
import { isIP } from "node:net";

// a Kubernetes pod's own namespace, when the suite runs inside the cluster
const SERVICE_ACCOUNT_NAMESPACE = "/var/run/secrets/kubernetes.io/serviceaccount/namespace";

export type Config = {
  // the deployment's public URL, as researchers use it: every page and API request goes here, never to in-cluster
  // addresses (decision 17)
  baseUrl: URL;
  // the approved researcher's login, and the denied researcher's (its plus-address); both share the password
  email: string;
  deniedEmail: string;
  password: string;
  // where the admin CLI runs: kubectl exec deploy/refcloud-admin-cli in this namespace
  namespace: string;
  // a kubectl context, for runs from a developer's machine (none inside the cluster)
  kubeContext?: string;
  // accept a local certificate authority's certificates: only for a *.localhost deployment
  ignoreTlsErrors: boolean;
  // a local deployment (*.localhost), whose test password is a throwaway: only there are Playwright traces kept, since
  // a trace records what's typed (the password) and the requests sent (the passport), and can't redact them
  local: boolean;
  // the address to reach the base URL's host at, for a *.localhost deployment from inside its cluster (the ingress
  // controller): Chromium resolves every *.localhost name to its own loopback, ignoring /etc/hosts
  resolveTo?: string;
};

export class ConfigError extends Error {}

function required(env: NodeJS.ProcessEnv, name: string): string {
  const value = env[name]?.trim();
  if (!value) {
    throw new ConfigError(
      `${name} is required. With helm test it comes from the Secret refcloud-journey-tests, which the operator ` +
        "creates once per environment (local setup creates its own): see deploy/helm/README.md, Journey tests",
    );
  }
  return value;
}

// name+tag@domain: the same mailbox, a different Kratos identity
export function plusAddress(email: string, tag: string): string {
  const at = email.lastIndexOf("@");
  if (at <= 0) {
    throw new ConfigError(`REFCLOUD_JOURNEY_EMAIL (${email}) isn't an email address`);
  }
  return `${email.slice(0, at)}+${tag}${email.slice(at)}`;
}

export function loadConfig(env: NodeJS.ProcessEnv = process.env): Config {
  const baseUrl = new URL(required(env, "REFCLOUD_JOURNEY_BASE_URL"));
  if (baseUrl.protocol !== "https:") {
    throw new ConfigError(`REFCLOUD_JOURNEY_BASE_URL must be https (got ${baseUrl.protocol})`);
  }
  const email = required(env, "REFCLOUD_JOURNEY_EMAIL");
  const ignoreTlsErrors = env.REFCLOUD_JOURNEY_IGNORE_TLS_ERRORS === "1";
  if (ignoreTlsErrors && !baseUrl.hostname.endsWith(".localhost")) {
    throw new ConfigError("REFCLOUD_JOURNEY_IGNORE_TLS_ERRORS is only for a *.localhost deployment");
  }
  const resolveTo = env.REFCLOUD_JOURNEY_RESOLVE_TO?.trim() || undefined;
  if (resolveTo && (!isIP(resolveTo) || !baseUrl.hostname.endsWith(".localhost"))) {
    throw new ConfigError(
      "REFCLOUD_JOURNEY_RESOLVE_TO must be an IP address, and is only for a *.localhost deployment",
    );
  }
  const inCluster = existsSync(SERVICE_ACCOUNT_NAMESPACE)
    ? readFileSync(SERVICE_ACCOUNT_NAMESPACE, "utf8").trim()
    : undefined;
  return {
    baseUrl,
    email,
    deniedEmail: plusAddress(email, "denied"),
    password: required(env, "REFCLOUD_JOURNEY_PASSWORD"),
    namespace: env.REFCLOUD_JOURNEY_NAMESPACE?.trim() || inCluster || "default",
    kubeContext: env.REFCLOUD_JOURNEY_KUBE_CONTEXT?.trim() || undefined,
    ignoreTlsErrors,
    local: baseUrl.hostname.endsWith(".localhost"),
    resolveTo,
  };
}
