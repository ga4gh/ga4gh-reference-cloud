import { defineConfig, devices } from "@playwright/test";

import { loadConfig } from "./src/config";

const config = loadConfig();

// one journey at a time, in order: they share the test accounts, and they change the deployment's state
export default defineConfig({
  testDir: "./journeys",
  fullyParallel: false,
  workers: 1,
  retries: 0,
  // a journey includes compute runs (the drs-checksum demo takes about 90 s)
  timeout: 10 * 60_000,
  expect: { timeout: 15_000 },
  reporter: [["list"]],
  // the image writes it under /tmp, which the chart mounts (the root filesystem is read-only there)
  outputDir: process.env.REFCLOUD_JOURNEY_OUTPUT_DIR || "test-results",
  use: {
    baseURL: config.baseUrl.toString(),
    ignoreHTTPSErrors: config.ignoreTlsErrors,
    // a failure's evidence shows only the suite's own users (decision 5). traces only locally: a trace records the typed
    // password and the passport in its requests, with no way to redact them (Task 4). screenshots show password
    // fields as dots
    trace: config.local ? "retain-on-failure" : "off",
    screenshot: "only-on-failure",
    // inside minikube, *.localhost must reach the ingress controller, not Chromium's own loopback. the API requests
    // resolve the name through /etc/hosts (the chart's hostAliases)
    launchOptions: config.resolveTo
      ? { args: [`--host-resolver-rules=MAP ${config.baseUrl.hostname} ${config.resolveTo}`] }
      : {},
  },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"] } }],
});
