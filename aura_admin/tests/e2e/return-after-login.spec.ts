import { expect, test, type Page } from "@playwright/test";

const app = process.env.PLAYWRIGHT_BASE_URL || "http://127.0.0.1:3000";

// ADM-2: signing in, or signing in again after the session ended, used to land on Overview
// whatever page the operator had opened. Now every way to /login carries `?next=` and the login
// page returns there; `next` is only followed when it is a same-origin console path
// (src/lib/next-path.ts, tests/unit/next-path.spec.ts for the full list of refusals).
// ADM-22: the sign-in shows that it is in progress.

// A redirect to /login changes the address before the page is hydrated, and a click that lands before then
// (slow under `next dev`) does nothing. So click again while the page is still the login page.
async function signInAfterRedirect(page: Page) {
  await expect(async () => {
    if (new URL(page.url()).pathname.endsWith("/login")) {
      await page.getByRole("button", { name: "Developer mock login" }).click({ timeout: 2_000 });
    }
    await expect(page).not.toHaveURL(/\/login/, { timeout: 5_000 });
  }).toPass({ timeout: 30_000 });
}

test("signed out, a deep link survives the sign-in", async ({ page }) => {
  await page.goto("/approvals?status=pending");
  await expect(page).toHaveURL(/\/login\?next=%2Fapprovals%3Fstatus%3Dpending$/);

  await signInAfterRedirect(page);
  await expect(page.getByRole("heading", { name: "Approvals", level: 1 })).toBeVisible();
  const landed = new URL(page.url());
  expect(landed.pathname).toBe("/approvals");
  expect(landed.search).toBe("?status=pending");
});

test("signed out, the console root goes to /login with no next", async ({ page }) => {
  await page.goto("/");
  await expect(page).toHaveURL(/\/login$/);
});

const REFUSED = [
  "//evil.example/providers",
  "/\\evil.example",
  "https://evil.example/",
  "/.//evil.example",
  "/login",
  "/step-up/callback",
];

for (const next of REFUSED) {
  test(`a next of ${JSON.stringify(next)} is ignored: the sign-in lands on Overview`, async ({ page }) => {
    await page.goto(`/login?next=${encodeURIComponent(next)}`);
    await page.getByRole("button", { name: "Developer mock login" }).click();
    await expect(page.getByRole("heading", { name: "Overview", level: 1 })).toBeVisible();
    const landed = new URL(page.url());
    expect(landed.origin).toBe(new URL(app).origin);
    expect(landed.pathname).toBe("/");
  });
}

test("a 401 from the API sends the page to /login with next, and back after the sign-in", async ({ page }) => {
  await page.goto("/login");
  await page.getByRole("button", { name: "Developer mock login" }).click();
  await expect(page.getByRole("heading", { name: "Overview", level: 1 })).toBeVisible();

  // The gateway refusing the page's call (as after the session was revoked): api.ts's 401 handling.
  await page.route("**/api/v3/admin/audit**", (route) =>
    route.fulfill({ status: 401, contentType: "application/json", body: JSON.stringify({ detail: "expired" }) }),
  );
  await page.getByRole("link", { name: "History", exact: true }).click();
  await expect(page).toHaveURL(/\/login\?next=%2Fhistory$/);
  await page.unroute("**/api/v3/admin/audit**");
  // The address changes before the login page's scripts have run, and a click before that is lost.
  await page.waitForLoadState("load");

  await signInAfterRedirect(page);
  await expect(page.getByRole("heading", { name: "History", level: 1 })).toBeVisible();
  expect(new URL(page.url()).pathname).toBe("/history");
});

test("the sign-in shows that it is in progress and cannot be started twice", async ({ page }) => {
  await page.goto("/login");
  let release: () => void = () => {};
  const held = new Promise<void>((resolve) => {
    release = resolve;
  });
  await page.route("**/api/auth/login", async (route) => {
    await held;
    await route.continue();
  });

  await page.getByRole("button", { name: "Developer mock login" }).click();
  await expect(page.getByTestId("login-status")).toHaveText("Signing in…");
  await expect(page.getByRole("button", { name: "Developer mock login" })).toBeDisabled();
  await expect(page.getByRole("button", { name: "SuperAdmin mock login" })).toBeDisabled();

  release();
  await expect(page.getByRole("heading", { name: "Overview", level: 1 })).toBeVisible();
});

test("a refused sign-in ends the pending state and says why", async ({ page }) => {
  await page.goto("/login");
  await page.route("**/api/auth/login", (route) =>
    route.fulfill({ status: 403, contentType: "application/json", body: JSON.stringify({ message: "Not an operator" }) }),
  );
  await page.getByRole("button", { name: "Developer mock login" }).click();
  // Next.js adds its own empty role="alert" route announcer, so find the login error by its text.
  await expect(page.getByRole("alert").filter({ hasText: "Not an operator" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Developer mock login" })).toBeEnabled();
  await expect(page.getByTestId("login-status")).toHaveText("");
});

test("without a Google client ID the login page says so", async ({ page }) => {
  // The suite's dev server has no NEXT_PUBLIC_GOOGLE_CLIENT_ID (playwright.config.ts).
  await page.goto("/login");
  await expect(page.getByTestId("google-missing")).toContainText("Google sign-in is not set up");
});
