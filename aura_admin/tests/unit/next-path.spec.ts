import { expect, test } from "@playwright/test";

import {
  afterSignIn,
  consolePathOf,
  loginPathFor,
  safeNextPath,
  withoutBasePath,
} from "../../src/lib/next-path";

// ADM-2: a sign-in returns to the page that sent the operator to /login. `next` comes from the
// address bar, so only a same-origin console path may be followed: anything that a browser would
// read as another host, and the login and step-up pages themselves, fall back to Overview.

test("a console path, with its query, is kept", () => {
  expect(safeNextPath("/providers")).toBe("/providers");
  expect(safeNextPath("/users?q=ada&page=2")).toBe("/users?q=ada&page=2");
  expect(safeNextPath("/settings/service-keys")).toBe("/settings/service-keys");
  expect(safeNextPath("/")).toBe("/");
  // The fragment never reaches a server; it is dropped.
  expect(safeNextPath("/audit#row-3")).toBe("/audit");
  // An encoded slash is a path character on this origin, not a host.
  expect(safeNextPath("/%2F%2Fevil.example")).toBe("/%2F%2Fevil.example");
});

const OPEN_REDIRECTS = [
  "//evil.example",
  "//evil.example/providers",
  "/\\evil.example",
  "/\\/evil.example",
  "\\\\evil.example",
  "https://evil.example/",
  "http:evil.example",
  "javascript:alert(1)",
  "evil.example",
  "providers",
  // A browser strips tabs and newlines while parsing: "/\t/evil.example" is "//evil.example".
  "/\t/evil.example",
  "/\n/evil.example",
  " /providers",
  // Dot segments that resolve to "//host".
  "/.//evil.example",
  "/a/..//evil.example",
  "/%2e//evil.example",
];

for (const raw of OPEN_REDIRECTS) {
  test(`refuses ${JSON.stringify(raw)}`, () => {
    expect(safeNextPath(raw)).toBeNull();
    expect(loginPathFor(raw)).toBe("/login");
    expect(afterSignIn(`?next=${encodeURIComponent(raw)}`, "")).toBe("/");
    expect(afterSignIn(`?next=${encodeURIComponent(raw)}`, "/console")).toBe("/console");
  });
}

test("refuses the login and step-up pages and the API (a loop, or not a page)", () => {
  for (const raw of [
    "/login",
    "/login/",
    "/login?next=/providers",
    "/x/../login",
    "/%6cogin",
    "/step-up/callback",
    "/step-up",
    "/api/v3/admin/me",
    "/api",
  ]) {
    expect(safeNextPath(raw), raw).toBeNull();
  }
  // Only those exact segments: a page that merely starts with the letters is fine.
  expect(safeNextPath("/login-history")).toBe("/login-history");
});

test("refuses empty, missing and oversized values", () => {
  expect(safeNextPath(null)).toBeNull();
  expect(safeNextPath(undefined)).toBeNull();
  expect(safeNextPath("")).toBeNull();
  expect(safeNextPath(`/${"a".repeat(3000)}`)).toBeNull();
  expect(safeNextPath("/%E0%A4%A")).toBeNull();
});

test("the login path carries next, except for Overview", () => {
  expect(loginPathFor("/providers?tab=1")).toBe("/login?next=%2Fproviders%3Ftab%3D1");
  expect(loginPathFor("/")).toBe("/login");
  expect(loginPathFor(null)).toBe("/login");
});

test("after sign-in: base path first, then next; Overview without one", () => {
  expect(afterSignIn("?next=%2Fusers%3Fq%3D1", "")).toBe("/users?q=1");
  expect(afterSignIn("?next=%2Fusers%3Fq%3D1", "/console")).toBe("/console/users?q=1");
  expect(afterSignIn("", "")).toBe("/");
  expect(afterSignIn("", "/console")).toBe("/console");
  expect(afterSignIn("?reason=role", "")).toBe("/");
});

test("the page path drops the base path and Next's _rsc parameter", () => {
  expect(withoutBasePath("/console/users", "/console")).toBe("/users");
  expect(withoutBasePath("/console", "/console")).toBe("/");
  expect(withoutBasePath("/consoles", "/console")).toBe("/consoles");
  expect(withoutBasePath("/users", "")).toBe("/users");
  expect(consolePathOf({ pathname: "/users", search: "?_rsc=1x2y&q=ada" })).toBe("/users?q=ada");
  expect(consolePathOf({ pathname: "/users", search: "?_rsc=1x2y" })).toBe("/users");
  expect(consolePathOf({ pathname: "/", search: "" })).toBe("/");
});
