import js from "@eslint/js";
import prettier from "eslint-config-prettier/flat";
import playwright from "eslint-plugin-playwright";
import { defineConfig, globalIgnores } from "eslint/config";
import tseslint from "typescript-eslint";

export default defineConfig([
  js.configs.recommended,
  ...tseslint.configs.recommended,
  { ...playwright.configs["flat/recommended"], files: ["journeys/**"] },
  // turns off stylistic rules that conflict with prettier, which owns formatting
  prettier,
  globalIgnores(["node_modules/**", "test-results/**", "playwright-report/**"]),
]);
