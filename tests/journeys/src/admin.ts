// The admin's steps: the admin CLI, run where the deployment runs it (kubectl exec into its pod), as an admin does.
// Its output can hold real researchers' details (e.g. visa list-requests), so only lines about the suite's own users
// are ever kept: nothing else reaches the report or the log (decision 5).

import { execFile } from "node:child_process";

import type { Config } from "./config";

const TIMEOUT_MS = 120_000;

export type AdminResult = { code: number; output: string };

// lines that mention one of the suite's users (by email or ID); every other line is dropped
export function onlyTestUsers(output: string, testUsers: string[]): string {
  const needles = testUsers.filter(Boolean).map((value) => value.toLowerCase());
  return output
    .split("\n")
    .filter((line) => needles.some((needle) => line.toLowerCase().includes(needle)))
    .join("\n");
}

// runs `refcloud <args>` in the admin CLI pod. resolves with the exit code and output (stdout and stderr together),
// filtered to the suite's users; rejects only when kubectl itself can't run
export function refcloud(config: Config, args: string[], testUsers: string[]): Promise<AdminResult> {
  const kubectl = [
    ...(config.kubeContext ? ["--context", config.kubeContext] : []),
    "--namespace",
    config.namespace,
    "exec",
    "deploy/refcloud-admin-cli",
    "--",
    "refcloud",
    ...args,
  ];
  return new Promise((resolve, reject) => {
    // no shell: each argument is passed as is
    execFile("kubectl", kubectl, { timeout: TIMEOUT_MS }, (error, stdout, stderr) => {
      const code = error ? (typeof error.code === "number" ? error.code : -1) : 0;
      if (error && code === -1) {
        reject(new Error(`kubectl could not run the admin CLI: ${error.message.split("\n")[0]}`));
        return;
      }
      resolve({ code, output: onlyTestUsers(`${stdout}\n${stderr}`, testUsers) });
    });
  });
}

// refcloud user delete, for the suite's leftovers before a run and its users after one. --if-exists: no user is fine
export async function deleteTestUser(config: Config, email: string): Promise<AdminResult> {
  const result = await refcloud(config, ["user", "delete", "--email", email, "--if-exists", "-y"], [email]);
  if (result.code !== 0) {
    throw new Error(`refcloud user delete failed for ${email} (exit ${result.code}): ${result.output}`);
  }
  return result;
}

// refcloud visa approve, deny or revoke for one of the suite's users
export async function setVisaRequest(
  config: Config,
  action: "approve" | "deny" | "revoke",
  userId: string,
  visaId: string,
): Promise<void> {
  const result = await refcloud(config, ["visa", action, "-u", userId, "-v", visaId], [userId]);
  if (result.code !== 0) {
    throw new Error(`refcloud visa ${action} failed (exit ${result.code}): ${result.output}`);
  }
}
