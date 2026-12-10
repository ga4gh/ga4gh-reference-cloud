// unit tests: npm test (spec 0016). coverage is reported, with no threshold
import path from "node:path";
import { defineConfig } from "vitest/config";

export default defineConfig({
  resolve: {
    // the "@/..." imports from tsconfig.json
    alias: { "@": path.resolve(import.meta.dirname) },
  },
  test: {
    include: ["**/*.test.{ts,tsx}"],
    exclude: ["node_modules/**", ".next/**"],
    environment: "node",
    coverage: {
      provider: "v8",
      include: ["app/**", "components/**", "utils/**"],
      reporter: ["text-summary", "html", "cobertura"],
      reportsDirectory: "coverage",
    },
  },
});
