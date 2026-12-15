import { cookies, headers } from "next/headers";
import { redirect } from "next/navigation";

import { Shell } from "@/components/shell";
import { LANG_COOKIE, parseLang, translate } from "@/lib/i18n";
import { CONSOLE_PATH_HEADER, loginPathFor } from "@/lib/next-path";
import { ACCESS_COOKIE, apiOrigin } from "@/lib/session";
import type { Me } from "@/lib/types";

type Session = { kind: "me"; me: Me } | { kind: "signed-out" } | { kind: "unavailable" };

/**
 * Who is signed in. Only the gateway refusing the token (401/403) means signed out; anything else
 * (a 5xx, an unreachable gateway) is an outage, and sending the operator to the login page then
 * reads as a sign-out while signing in again fails too (audit A4). Same rule as middleware.ts.
 */
async function loadMe(): Promise<Session> {
  const token = (await cookies()).get(ACCESS_COOKIE)?.value;
  if (!token) {
    return { kind: "signed-out" };
  }
  let response: Response;
  try {
    response = await fetch(`${apiOrigin()}/api/v3/admin/me`, {
      headers: { Authorization: `Bearer ${token}` },
      cache: "no-store",
    });
  } catch {
    return { kind: "unavailable" };
  }
  if (response.status === 401 || response.status === 403) {
    return { kind: "signed-out" };
  }
  if (!response.ok) {
    return { kind: "unavailable" };
  }
  return { kind: "me", me: (await response.json()) as Me };
}

export default async function ConsoleLayout({ children }: { children: React.ReactNode }) {
  const session = await loadMe();
  if (session.kind === "unavailable") {
    const lang = parseLang((await cookies()).get(LANG_COOKIE)?.value);
    return (
      <main className="mx-auto max-w-lg px-4 py-16">
        <h1 className="mb-2 text-lg font-semibold">{translate(lang, "console.outageTitle")}</h1>
        <p role="alert" className="text-[13.5px] text-muted">
          {translate(lang, "console.outageBody")}
        </p>
      </main>
    );
  }
  if (session.kind === "signed-out") {
    // Back to this page after the sign-in (ADM-2). middleware.ts names it; loginPathFor drops
    // anything that is not a safe console path.
    redirect(loginPathFor((await headers()).get(CONSOLE_PATH_HEADER)));
  }
  const { me } = session;
  if (!me.is_admin) {
    // /admin/me admits Developer, but every page's data needs Admin (audit INT-042).
    redirect("/login?reason=role");
  }
  return <Shell me={me}>{children}</Shell>;
}
