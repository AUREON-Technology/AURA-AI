import { readdirSync } from "node:fs";
import path from "node:path";

import { expect, test } from "@playwright/test";

import { NAV_SECTIONS } from "../../src/lib/nav";
import { MOVED_PAGES } from "../../src/lib/redirects";

// The seven-section layout (2026-12-13) moved most console pages. next.config.ts redirects every
// old address (src/lib/redirects.ts); this pins the map against the pages that exist, so a page
// moved again later cannot leave an old address pointing nowhere, and the sidebar and tabs only
// link to real pages.

const APP = path.join(__dirname, "..", "..", "app");

/** Every page's address: route groups such as "(console)" are not part of the URL. */
function pageRoutes(dir = APP, segments: string[] = []): string[] {
  const routes: string[] = [];
  for (const entry of readdirSync(dir, { withFileTypes: true })) {
    if (entry.isDirectory()) {
      if (entry.name === "api") continue;
      const next = /^\(.+\)$/.test(entry.name) ? segments : [...segments, entry.name];
      routes.push(...pageRoutes(path.join(dir, entry.name), next));
    } else if (entry.name === "page.tsx") {
      routes.push(`/${segments.join("/")}`);
    }
  }
  return routes;
}

const routes = new Set(pageRoutes());

test("every old address goes straight to a page that exists", () => {
  for (const { from, to } of MOVED_PAGES) {
    const target = to.split("?")[0];
    expect(routes.has(target), `${from} -> ${to}`).toBe(true);
    // One hop: no redirect lands on an address that redirects again.
    expect(MOVED_PAGES.some((row) => row.from === target), `${to} redirects again`).toBe(false);
  }
});

test("no old address is still a page, and each is listed once", () => {
  const sources = MOVED_PAGES.map((row) => row.from);
  expect(new Set(sources).size).toBe(sources.length);
  for (const source of sources) {
    // Redirects run before the file system, so a page left at an old address could never open.
    expect(routes.has(source), `${source} is still a page`).toBe(false);
  }
});

test("only one-to-one moves are permanent", () => {
  const temporary = MOVED_PAGES.filter((row) => !row.permanent).map((row) => row.from);
  expect(temporary.sort()).toEqual(["/access", "/adaptation/companies", "/adaptation/members", "/ai", "/health", "/settings/changes", "/settings/service-keys"]);
});

test("every sidebar section and tab links to a page that exists", () => {
  expect(NAV_SECTIONS.map((section) => section.label)).toEqual([
    "nav.health",
    "nav.aiStack",
    "nav.knowledge",
    "nav.companies",
    "nav.peopleBilling",
    "nav.approvals",
    "nav.care",
    "nav.history",
    "nav.platform",
  ]);
  for (const section of NAV_SECTIONS) {
    expect(routes.has(section.href), section.href).toBe(true);
    for (const tab of section.tabs ?? []) {
      expect(routes.has(tab.href), tab.href).toBe(true);
    }
  }
});
