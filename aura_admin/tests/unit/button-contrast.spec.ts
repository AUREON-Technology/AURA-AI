import { readFileSync } from "node:fs";
import { join } from "node:path";

import { expect, test } from "@playwright/test";

// DS-1: the primary button, the brand mark and the command palette's selected icon put white text
// on a 135deg gradient. The old stops (--brand #6366f1 -> --brand-2 #8b5cf6) measured 4.47 and
// 4.23:1 against white, under WCAG AA's 4.5:1 for normal text. They now use --brand-strong ->
// --brand-2-strong, which must clear 4.5:1 at every point of the gradient, in both themes, and
// under the hover's brightness(1.1) too.
//
// Reads the tokens from app/globals.css itself, so a token edit that breaks the pair fails here.

const css = readFileSync(join(__dirname, "../../app/globals.css"), "utf8");
const button = readFileSync(join(__dirname, "../../src/components/ui/button.tsx"), "utf8");
const brand = readFileSync(join(__dirname, "../../src/components/brand.tsx"), "utf8");
const palette = readFileSync(join(__dirname, "../../src/components/command-palette.tsx"), "utf8");

function tokens(block: string): Record<string, string> {
  const out: Record<string, string> = {};
  for (const m of block.matchAll(/--([\w-]+):\s*([^;]+?);/g)) out[m[1]] = m[2].trim();
  return out;
}

const lightStart = css.indexOf("@media (prefers-color-scheme: light)");
const dark = tokens(css.slice(css.indexOf(":root {"), lightStart));
const light = { ...dark, ...tokens(css.slice(css.indexOf(":root {", lightStart), css.indexOf("@theme inline"))) };

type Rgb = [number, number, number];

function hex(value: string): Rgb {
  const m = value.match(/^#([0-9a-f]{6})$/i);
  if (!m) throw new Error(`expected #rrggbb, got ${value}`);
  const n = parseInt(m[1], 16);
  return [(n >> 16) & 255, (n >> 8) & 255, n & 255];
}

function luminance([r, g, b]: Rgb): number {
  const f = (v: number) => {
    const s = v / 255;
    return s <= 0.04045 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4;
  };
  return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b);
}

function onWhite(c: Rgb): number {
  return 1.05 / (luminance(c) + 0.05);
}

/** The lowest white-text ratio along an sRGB gradient, with a brightness() filter applied. */
function worstAlong(from: Rgb, to: Rgb, brightness = 1): number {
  let worst = Infinity;
  for (let i = 0; i <= 100; i++) {
    const t = i / 100;
    const c = from.map((v, k) => Math.min(255, (v + (to[k] - v) * t) * brightness)) as Rgb;
    worst = Math.min(worst, onWhite(c));
  }
  return worst;
}

test("white-text gradients use the strong brand stops", () => {
  expect(button).toContain("from-brand-strong to-brand-2-strong text-white");
  expect(button).toContain("hover:brightness-110");
  expect(brand).toContain("from-brand-strong to-brand-2-strong");
  expect(palette).toContain("from-brand-strong to-brand-2-strong text-white");
  expect(css).toContain("--color-brand-strong: var(--brand-strong);");
  expect(css).toContain("--color-brand-2-strong: var(--brand-2-strong);");
});

for (const [name, theme] of [
  ["dark", dark],
  ["light", light],
] as const) {
  test(`${name}: white on the primary gradient is >= 4.5:1 everywhere, hovered too`, () => {
    const from = hex(theme["brand-strong"]);
    const to = hex(theme["brand-2-strong"]);
    const rest = worstAlong(from, to);
    const hover = worstAlong(from, to, 1.1);
    expect(rest, `at rest ${rest.toFixed(2)}:1`).toBeGreaterThanOrEqual(4.5);
    expect(hover, `hovered ${hover.toFixed(2)}:1`).toBeGreaterThanOrEqual(4.5);
  });
}
