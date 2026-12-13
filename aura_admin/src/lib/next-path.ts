// Where the console returns to after sign-in (ADM-2).
//
// Every way to the login page (the session gate in middleware.ts, the console layout, a 401 from
// the /api/v3 proxy in api.ts) passes the page the operator was on as `?next=<path+search>`, and
// the login page goes there once the sign-in succeeds instead of always landing on Overview.
//
// `next` comes from the address bar, so anyone can put anything in it. Only a same-origin path is
// followed: it must start with exactly one "/", carry no backslash, whitespace or control
// character (a browser rewrites those while parsing, so "/\evil.example" or "/\t/evil.example"
// become "//evil.example", another host), and must not be the login or step-up pages themselves
// (a loop) or the API. Anything else falls back to Overview.
//
// Paths are relative to the console's base path: empty on Railway, "/console" on the VPS stacks
// (next.config.ts). The caller adds the base path when it navigates.

export const NEXT_PARAM = "next";

/** Set by middleware.ts on the forwarded request: the page being rendered, for the console layout. */
export const CONSOLE_PATH_HEADER = "x-console-path";

const MAX_LENGTH = 2048;
const PROBE_ORIGIN = "http://console.invalid";
const REFUSED = ["/login", "/step-up", "/api"];

function hasUnsafeCharacter(value: string): boolean {
  for (let i = 0; i < value.length; i++) {
    const code = value.charCodeAt(i);
    if (code <= 0x20 || code === 0x7f || value[i] === "\\") {
      return true;
    }
  }
  return false;
}

function refusedPath(pathname: string): boolean {
  let decoded = pathname;
  try {
    decoded = decodeURIComponent(pathname);
  } catch {
    return true;
  }
  return REFUSED.some(
    (prefix) =>
      pathname === prefix ||
      pathname.startsWith(`${prefix}/`) ||
      decoded === prefix ||
      decoded.startsWith(`${prefix}/`),
  );
}

/**
 * `raw` as a console path (pathname plus query) when it is safe to send the operator to after
 * sign-in, else null. The fragment is dropped.
 */
export function safeNextPath(raw: string | null | undefined): string | null {
  if (typeof raw !== "string" || raw.length === 0 || raw.length > MAX_LENGTH) {
    return null;
  }
  if (raw[0] !== "/" || raw[1] === "/" || hasUnsafeCharacter(raw)) {
    return null;
  }
  let url: URL;
  try {
    url = new URL(raw, PROBE_ORIGIN);
  } catch {
    return null;
  }
  // Dot segments are resolved by the parse: "/.//evil.example" comes out as "//evil.example", a
  // host again, so the result is checked as well as the input.
  if (url.origin !== PROBE_ORIGIN || url.pathname.startsWith("//") || refusedPath(url.pathname)) {
    return null;
  }
  return `${url.pathname}${url.search}`;
}

/**
 * The login page's path (relative to the base path) that returns to `here` after sign-in. Overview
 * ("/") is where a sign-in lands anyway, so it adds nothing.
 */
export function loginPathFor(here: string | null | undefined): string {
  const next = safeNextPath(here);
  if (!next || next === "/") {
    return "/login";
  }
  return `/login?${NEXT_PARAM}=${encodeURIComponent(next)}`;
}

/** `pathname` with the console's base path taken off the front ("/console/people" -> "/people"). */
export function withoutBasePath(pathname: string, basePath: string): string {
  if (!basePath) {
    return pathname;
  }
  if (pathname === basePath) {
    return "/";
  }
  return pathname.startsWith(`${basePath}/`) ? pathname.slice(basePath.length) : pathname;
}

/**
 * The page a request is for, as a console path: Next's own `_rsc` cache-busting parameter (sent on
 * client navigations and prefetches) is not part of the page.
 */
export function consolePathOf(url: { pathname: string; search: string }): string {
  const params = new URLSearchParams(url.search);
  params.delete("_rsc");
  const query = params.toString();
  return query ? `${url.pathname}?${query}` : url.pathname;
}

/** Where to go once signed in: the safe `next` from the login page's query, else Overview. */
export function afterSignIn(search: string, basePath: string): string {
  const next = safeNextPath(new URLSearchParams(search).get(NEXT_PARAM));
  return next ? `${basePath}${next}` : basePath || "/";
}
