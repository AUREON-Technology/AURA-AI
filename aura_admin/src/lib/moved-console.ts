import { ACCESS_COOKIE, REFRESH_COOKIE, apiOrigin } from "./session";

// The console moves from console.aureon-ai.tech to aura-console.aureon-ai.tech, and the old name goes
// to AUREON's own console, a different service (docs/plans/aura-new-addresses_plan.md, stages 4, 5).
//
// A browser keeps sending the old name whatever cookies it holds for it, for up to 30 days. So
// before the name changes hands, every operator who opens the old address is signed out there: the
// session ends at the gateway, both cookies are deleted, and the browser lands on the same page of
// the new address, to sign in once.
//
// AURA_CONSOLE_FORWARD_TO (https://aura-console.aureon-ai.tech) turns this on. Unset, the default,
// both addresses serve the console.

export const OLD_CONSOLE_HOST = "console.aureon-ai.tech";

/** Where a page asked for at the old address now lives, or null when nothing is to be forwarded. */
export function movedConsoleUrl(
  host: string | null,
  pathAndQuery: string,
  forwardTo: string | undefined = process.env.AURA_CONSOLE_FORWARD_TO,
): string | null {
  if (!forwardTo || host?.split(",")[0].trim().toLowerCase().replace(/:443$/, "") !== OLD_CONSOLE_HOST) {
    return null;
  }
  let origin: URL;
  try {
    origin = new URL(forwardTo);
  } catch {
    return null;
  }
  if (origin.protocol !== "https:" || origin.hostname === OLD_CONSOLE_HOST) {
    return null; // a wrong value must not send operators in a circle or off TLS
  }
  // The path is appended to the origin, never resolved against it: "//evil.example" stays a path.
  return `${origin.origin}${pathAndQuery.startsWith("/") ? pathAndQuery : `/${pathAndQuery}`}`;
}

type CookieJar = { get(name: string): { value: string } | undefined };

/** End this browser's session at the gateway, as signing out does. A failure does not stop the move. */
export async function endSession(cookies: CookieJar, send: typeof fetch = fetch): Promise<void> {
  const access = cookies.get(ACCESS_COOKIE)?.value;
  const refresh = cookies.get(REFRESH_COOKIE)?.value;
  const quietly = (path: string, init: RequestInit) =>
    send(`${apiOrigin()}${path}`, { method: "POST", signal: AbortSignal.timeout(3000), ...init }).catch(() => undefined);
  if (access) {
    // A Super Admin's step-up grant must not outlive the session (app/api/auth/logout/route.ts).
    await quietly("/api/v3/admin/control/step-up/revoke", { headers: { authorization: `Bearer ${access}` } });
  }
  if (refresh) {
    await quietly("/api/v3/auth/revoke", {
      headers: { "content-type": "application/json" },
      body: JSON.stringify({ refresh_token: refresh }),
    });
  }
}
