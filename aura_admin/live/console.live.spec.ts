import { createHmac, randomBytes } from "node:crypto";

import { type BrowserContext, type Page, expect, test } from "@playwright/test";

// Synthetic operators for the disposable stack only: the secret is generated per run by the
// orchestrator, and issuer/audience "aura-qa" match no deployment. This sets the cookies the
// console's login route sets; the Google sign-in handshake itself is NOT covered here.
const SECRET = process.env.AURA_QA_JWT_SECRET;

function token(role: string, ttlSeconds = 3600): string {
  if (!SECRET) throw new Error("AURA_QA_JWT_SECRET is not set");
  const uid = `web-${randomBytes(5).toString("hex")}`;
  const now = Math.floor(Date.now() / 1000);
  const part = (value: object) => Buffer.from(JSON.stringify(value)).toString("base64url");
  const body = `${part({ alg: "HS256", typ: "JWT" })}.${part({
    sub: uid, email: `${uid}@example.com`, role, email_verified: true,
    iat: now, exp: now + ttlSeconds, iss: "aura-qa", aud: "aura-qa-api",
  })}`;
  return `${body}.${createHmac("sha256", SECRET).update(body).digest("base64url")}`;
}

async function signIn(context: BrowserContext, baseURL: string, access: string) {
  await context.addCookies([
    { name: "aura_access", value: access, url: baseURL, httpOnly: true, sameSite: "Strict" },
    { name: "aura_refresh", value: "synthetic-not-redeemable", url: baseURL, httpOnly: true, sameSite: "Strict" },
  ]);
}

const PAGES = [
  "/", "/access", "/approvals", "/audit", "/customers", "/knowledge", "/learning", "/models",
  "/prompts", "/providers", "/settings", "/settings/aura", "/settings/changes", "/settings/cloudflare",
  "/settings/keys", "/settings/monitoring", "/settings/railway", "/settings/space", "/settings/vector",
];

function watch(page: Page) {
  const problems: string[] = [];
  page.on("pageerror", (error) => problems.push(`script error: ${error.message}`));
  page.on("response", (response) => {
    // 501/503 are how the gateway says an optional integration is not configured here.
    if (response.status() === 500 || response.status() === 502) {
      problems.push(`${response.status()} from ${new URL(response.url()).pathname}`);
    }
  });
  page.on("console", (message) => {
    if (message.type() === "error" && /Content Security Policy|Hydration|Uncaught/i.test(message.text())) {
      problems.push(`console: ${message.text().slice(0, 200)}`);
    }
  });
  return problems;
}

test.describe("every console page, as a SuperAdmin, against the real gateway", () => {
  for (const path of PAGES) {
    test(`${path} renders without server or script errors`, async ({ page, context, baseURL }) => {
      await signIn(context, baseURL!, token("SuperAdmin"));
      const problems = watch(page);
      const response = await page.goto(path);
      expect(response?.status(), "page status").toBeLessThan(400);
      await expect(page).not.toHaveURL(/\/login/);
      await page.waitForLoadState("networkidle");
      await expect(page.locator("h1, h2").first()).toBeVisible();
      const overflow = await page.evaluate(
        () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
      );
      expect.soft(overflow, "horizontal overflow in pixels").toBeLessThanOrEqual(2);
      expect(problems).toEqual([]);
    });
  }
});

test.describe("who may not get in", () => {
  test("an anonymous visitor is sent to the login page", async ({ page }) => {
    await page.goto("/access");
    await expect(page).toHaveURL(/\/login/);
  });

  test("an ordinary user's session shows no administration data", async ({ page, context, baseURL }) => {
    await signIn(context, baseURL!, token("User"));
    const served: number[] = [];
    page.on("response", (response) => {
      if (response.url().includes("/api/v3/admin/")) served.push(response.status());
    });
    await page.goto("/audit");
    await page.waitForLoadState("networkidle");
    expect(served.filter((status) => status === 200), "admin data served to a User").toEqual([]);
  });

  test("a tampered token is not accepted", async ({ page, context, baseURL }) => {
    const good = token("SuperAdmin");
    await signIn(context, baseURL!, `${good.slice(0, -6)}AAAAAA`);
    const served: number[] = [];
    page.on("response", (response) => {
      if (response.url().includes("/api/v3/admin/")) served.push(response.status());
    });
    await page.goto("/audit");
    await page.waitForLoadState("networkidle");
    expect(served.filter((status) => status === 200)).toEqual([]);
  });

  test("signing out ends the session", async ({ page, context, baseURL }) => {
    await signIn(context, baseURL!, token("SuperAdmin"));
    await page.goto("/");
    const result = await page.evaluate(async () => (await fetch("/api/auth/logout", { method: "POST",
      headers: { "content-type": "application/json" }, body: "{}" })).status);
    expect(result).toBeLessThan(400);
    await page.goto("/access");
    await expect(page).toHaveURL(/\/login/);
  });
});
