import { execFileSync } from "node:child_process";
import { readFileSync } from "node:fs";
import { join } from "node:path";

import { expect, test } from "@playwright/test";

// The console's colour tokens are generated from design/tokens/aura.tokens.json, the file the
// Flutter app's AuraPalette is built from. A hand edit to the generated block in globals.css, or a
// JSON edit without re-running the generator, would let the two products drift apart again.

const repoRoot = join(__dirname, "../../..");
const generator = join(repoRoot, "design/tokens/build.mjs");

test("globals.css matches design/tokens/aura.tokens.json", () => {
  // Exits non-zero, with the stale file named, when an output differs from the source.
  const out = execFileSync(process.execPath, [generator, "--check"], { encoding: "utf8" });
  expect(out).toContain("up to date");
});

test("shared roles carry the app palette's values", () => {
  const source = JSON.parse(readFileSync(join(repoRoot, "design/tokens/aura.tokens.json"), "utf8"));
  const css = readFileSync(join(__dirname, "../../app/globals.css"), "utf8");
  const light = css.slice(css.indexOf("@media (prefers-color-scheme: light)"));
  const dark = css.slice(0, css.indexOf("@media (prefers-color-scheme: light)"));
  expect(dark).toContain(`--bg: ${source.color.aura.dark.background.toLowerCase()};`);
  expect(dark).toContain(`--muted: ${source.color.aura.dark.textSecondary.toLowerCase()};`);
  expect(light).toContain(`--bg: ${source.color.aura.light.background.toLowerCase()};`);
  expect(light).toContain(`--muted: ${source.color.aura.light.textSecondary.toLowerCase()};`);
});
