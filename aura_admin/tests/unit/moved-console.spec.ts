import { expect, test } from "@playwright/test";
import { NextRequest } from "next/server";

import { middleware } from "../../middleware";
import { movedConsoleUrl } from "../../src/lib/moved-console";

// The console leaves console.aureon-ai.tech, which AUREON's own console then takes over
// (docs/plans/aura-new-addresses_plan.md). The old address must sign everyone out before that.

const OLD = "console.aureon-ai.tech";
const NEW = "https://aura-console.aureon-ai.tech";

test("nothing is forwarded until it is switched on", () => {
  expect(movedConsoleUrl(OLD, "/people", undefined)).toBeNull();
  expect(movedConsoleUrl(OLD, "/people", "")).toBeNull();
});

test("only the old address is forwarded, to the same page", () => {
  expect(movedConsoleUrl(OLD, "/people?q=a%20b", NEW)).toBe(`${NEW}/people?q=a%20b`);
  expect(movedConsoleUrl("Console.AUREON-ai.tech:443", "/", `${NEW}/`)).toBe(`${NEW}/`);
  for (const host of ["aura-console.aureon-ai.tech", "healthcheck.railway.app", "localhost:3000", "", null]) {
    expect(movedConsoleUrl(host, "/people", NEW)).toBeNull();
  }
});

test("a wrong setting or a crafted path cannot send an operator elsewhere", () => {
  for (const wrong of ["aura-console.aureon-ai.tech", "http://aura-console.aureon-ai.tech", `https://${OLD}`]) {
    expect(movedConsoleUrl(OLD, "/people", wrong)).toBeNull();
  }
  expect(new URL(movedConsoleUrl(OLD, "//evil.example/x", NEW) as string).origin).toBe(NEW);
});

test.describe("at the old address, once switched on", () => {
  const realFetch = globalThis.fetch;
  let calls: { url: string; body: string; authorization: string | null }[] = [];

  test.beforeEach(() => {
    calls = [];
    process.env.AURA_CONSOLE_FORWARD_TO = NEW;
  });
  test.afterEach(() => {
    globalThis.fetch = realFetch;
    delete process.env.AURA_CONSOLE_FORWARD_TO;
  });

  function gateway(answer: () => Promise<Response>) {
    globalThis.fetch = (async (url: RequestInfo | URL, init?: RequestInit) => {
      calls.push({
        url: String(url),
        body: String(init?.body ?? ""),
        authorization: new Headers(init?.headers).get("authorization"),
      });
      return answer();
    }) as typeof fetch;
  }

  const visit = (cookie = "") =>
    middleware(
      new NextRequest("http://internal:3000/people?q=1", { headers: { "x-forwarded-host": OLD, ...(cookie && { cookie }) } }),
    );

  function expectForwardedAndSignedOut(response: Response) {
    expect(response.status).toBe(302);
    expect(response.headers.get("location")).toBe(`${NEW}/people?q=1`);
    const cookies = response.headers.getSetCookie();
    for (const name of ["aura_access", "aura_refresh"]) {
      const deleted = cookies.find((c) => c.startsWith(`${name}=;`));
      expect(deleted).toContain("Max-Age=0");
      expect(deleted).toContain("Path=/");
    }
  }

  test("the session ends at the gateway and both cookies are deleted", async () => {
    gateway(async () => new Response("{}"));
    expectForwardedAndSignedOut(await visit("aura_access=acc; aura_refresh=ref"));
    expect(calls.map((c) => new URL(c.url).pathname)).toEqual([
      "/api/v3/admin/control/step-up/revoke",
      "/api/v3/auth/revoke",
    ]);
    expect(calls[0].authorization).toBe("Bearer acc");
    expect(JSON.parse(calls[1].body)).toEqual({ refresh_token: "ref" });
  });

  test("a gateway that does not answer does not keep an operator at the old address", async () => {
    gateway(() => Promise.reject(new Error("down")));
    expectForwardedAndSignedOut(await visit("aura_access=acc; aura_refresh=ref"));
  });

  test("someone with no session is only forwarded", async () => {
    gateway(async () => new Response("{}"));
    expectForwardedAndSignedOut(await visit());
    expect(calls).toEqual([]);
  });
});
