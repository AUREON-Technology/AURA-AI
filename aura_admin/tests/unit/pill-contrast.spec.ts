import { readFileSync } from "node:fs";
import { join } from "node:path";

import { expect, test } from "@playwright/test";

// UI-010 / A11Y-001: status pills are 12 px text, so WCAG AA is 4.5:1, on every surface a pill can
// sit on in either theme: the card, a hovered row, a surface-variant block and the page. The pill's
// own fill is a translucent "soft" tint composited over that surface, so the ratio is computed on
// the composite, not on the surface.
//
// Reads the tokens from app/globals.css itself, so a token edit that breaks a pair fails here.

const css = readFileSync(join(__dirname, "../../app/globals.css"), "utf8");
const badge = readFileSync(join(__dirname, "../../src/components/ui/badge.tsx"), "utf8");

/** `--name: value;` pairs of one block. */
function tokens(block: string): Record<string, string> {
  const out: Record<string, string> = {};
  for (const m of block.matchAll(/--([\w-]+):\s*([^;]+?);/g)) out[m[1]] = m[2].trim();
  return out;
}

const darkBlock = css.slice(css.indexOf(":root {"), css.indexOf("@media (prefers-color-scheme: light)"));
const lightStart = css.indexOf("@media (prefers-color-scheme: light)");
const lightBlock = css.slice(css.indexOf(":root {", lightStart), css.indexOf("@theme inline"));
const dark = tokens(darkBlock);
const light = { ...dark, ...tokens(lightBlock) };

type Rgba = [number, number, number, number];

function parse(value: string): Rgba {
  const hex = value.match(/^#([0-9a-f]{6})$/i);
  if (hex) {
    const n = parseInt(hex[1], 16);
    return [(n >> 16) & 255, (n >> 8) & 255, n & 255, 1];
  }
  const rgba = value.match(/^rgba?\(([^)]+)\)$/);
  if (rgba) {
    const p = rgba[1].split(",").map((s) => parseFloat(s));
    return [p[0], p[1], p[2], p[3] ?? 1];
  }
  throw new Error(`cannot parse colour: ${value}`);
}

function over([r, g, b, a]: Rgba, bg: Rgba): Rgba {
  return [r * a + bg[0] * (1 - a), g * a + bg[1] * (1 - a), b * a + bg[2] * (1 - a), 1];
}

function luminance([r, g, b]: Rgba): number {
  const f = (v: number) => {
    const s = v / 255;
    return s <= 0.03928 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4;
  };
  return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b);
}

function ratio(a: Rgba, b: Rgba): number {
  const [hi, lo] = [luminance(a), luminance(b)].sort((x, y) => y - x);
  return (hi + 0.05) / (lo + 0.05);
}

// tone -> [text token, soft fill token], as badge.tsx spells them (checked below).
const TONES: Record<string, [string, string]> = {
  ok: ["ok-text", "ok-soft"],
  warn: ["warn-text", "warn-soft"],
  bad: ["bad-text", "bad-soft"],
  brand: ["super", "brand-soft"],
};
const SURFACES = ["bg-elev", "bg-hover", "bg-soft", "bg"];

test("badge tones use the pill text tokens this test measures", () => {
  expect(badge).toContain("bg-ok-soft text-ok-text");
  expect(badge).toContain("bg-warn-soft text-warn-text");
  expect(badge).toContain("bg-bad-soft text-bad-text");
  expect(badge).toContain("text-super");
});

for (const [themeName, theme] of [
  ["dark", dark],
  ["light", light],
] as const) {
  for (const [tone, [textToken, softToken]] of Object.entries(TONES)) {
    for (const surface of SURFACES) {
      test(`${themeName} ${tone} pill text is >= 4.5:1 on ${surface}`, () => {
        const text = theme[textToken];
        expect(text, `--${textToken} is not defined`).toBeTruthy();
        const fill = over(parse(theme[softToken]), parse(theme[surface]));
        const r = ratio(parse(text), fill);
        expect(r, `${tone} on ${surface}: ${r.toFixed(2)}:1`).toBeGreaterThanOrEqual(4.5);
      });
    }
  }

  test(`${themeName} neutral pill (muted on surface-variant) is >= 4.5:1`, () => {
    const r = ratio(parse(theme.muted), parse(theme["bg-soft"]));
    expect(r).toBeGreaterThanOrEqual(4.5);
  });
}
