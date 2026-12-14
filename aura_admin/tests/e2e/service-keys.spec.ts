import { expect, test, type APIRequestContext, type Page } from "@playwright/test";

// Service keys (ADR-029; aura_core/api/admin_service_keys.py): list, issue, revoke. A Settings tab
// until 2026-12-13, now a part of Platform > Keys with every other key.
// Super Admin only. The token is in the answer to the issue call once and nowhere else, so these
// specs check it is shown once, can be copied, and is gone after dismissing it or reloading.

const gateway = process.env.AURA_API_URL || "http://127.0.0.1:8010";
const TOKEN = /^aurask_[0-9a-f]{16}_[A-Za-z0-9_-]{43}$/;

type Ops = { issued_tokens: string[]; issue_headers: (string | null)[] };

async function ops(request: APIRequestContext) {
  return (await (await request.get(`${gateway}/__test/ops`)).json()) as Ops;
}

test.beforeEach(async ({ request }) => {
  await request.post(`${gateway}/__test/reset-ops?area=service-keys`);
});

async function openKeys(page: Page) {
  await page.goto("/login");
  await page.getByRole("button", { name: "SuperAdmin mock login" }).click();
  // Sign-in lands on Overview by a client-side redirect; navigating before it finishes aborts it.
  await expect(page.getByRole("heading", { name: "Overview", level: 1 })).toBeVisible();
  await page.goto("/platform/keys");
  await expect(page.getByTestId("service-keys-panel")).toBeVisible();
}

async function issue(page: Page, { name, rate }: { name: string; rate?: string }) {
  await page.getByLabel("Name", { exact: true }).fill(name);
  if (rate) await page.getByLabel("Requests per minute").fill(rate);
  await page.getByRole("button", { name: "Issue key" }).click();
  await page.getByLabel("Type issue").fill("issue");
  await page.getByRole("button", { name: "Confirm" }).click();
}

test("the tab lists each key with its principal, routes, rate and status, and no token", async ({ page }) => {
  await openKeys(page);
  const row = page.getByTestId("service-key-flame-in-freefall");
  await expect(row).toContainText("service:flame-in-freefall");
  await expect(row).toContainText("POST /api/v3/chat");
  await expect(row).toContainText("10 / min");
  await expect(row).toContainText("root@aura.ai");
  await expect(row.getByText("Active")).toBeVisible();
  await expect(page.getByText(/aurask_/)).toHaveCount(0);
  // They sit on Platform's Keys tab, under their own heading.
  await expect(page.getByRole("heading", { name: "Service keys", level: 2 })).toBeVisible();
  await expect(page.getByRole("navigation", { name: "Platform tabs" }).getByRole("link", { name: "Keys", exact: true })).toHaveAttribute(
    "aria-current",
    "page",
  );
});

test("issuing a key shows its token once, copyable, and never again", async ({ page, request, context }) => {
  await context.grantPermissions(["clipboard-read", "clipboard-write"]);
  await openKeys(page);

  await page.getByLabel("Knowledge: add documents").check();
  await issue(page, { name: "ledger-bot", rate: "25" });

  const token = page.getByTestId("service-key-token");
  await expect(token).toBeVisible();
  const shown = (await token.textContent()) ?? "";
  expect(shown).toMatch(TOKEN);
  expect((await ops(request)).issued_tokens).toEqual([shown]);

  // The list has the new key (both routes, its own rate) and still no token.
  const row = page.getByTestId("service-key-ledger-bot");
  await expect(row).toContainText("POST /api/v3/knowledge/documents");
  await expect(row).toContainText("POST /api/v3/chat");
  await expect(row).toContainText("25 / min");
  await expect(row).not.toContainText("aurask_");

  await page.getByRole("button", { name: "Copy token" }).click();
  await expect(page.getByText("Copied.")).toBeVisible();
  expect(await page.evaluate(() => navigator.clipboard.readText())).toBe(shown);

  // Nothing keeps it: not storage, not the URL.
  const stored = await page.evaluate(() => JSON.stringify([{ ...localStorage }, { ...sessionStorage }]));
  expect(stored).not.toContain(shown);
  expect(page.url()).not.toContain("aurask_");

  // Dismissing clears it, and a reload cannot bring it back.
  await page.getByRole("button", { name: "I have stored it, hide it" }).click();
  await expect(token).toHaveCount(0);
  await page.reload();
  await expect(page.getByTestId("service-key-ledger-bot")).toBeVisible();
  await expect(page.getByTestId("service-key-token")).toHaveCount(0);
  expect(await page.content()).not.toContain(shown);
});

test("a name or route the gateway would refuse is stopped in the dialog, before anything is sent", async ({ page, request }) => {
  await openKeys(page);

  await issue(page, { name: "Bad Name" });
  await expect(page.getByText("The name must be lower-case letters, digits and '-'")).toBeVisible();
  await page.getByRole("button", { name: "Cancel" }).click();

  await page.getByLabel("Name", { exact: true }).fill("no-routes");
  await page.getByLabel("Chat: ask AURA").uncheck();
  await page.getByRole("button", { name: "Issue key" }).click();
  await page.getByLabel("Type issue").fill("issue");
  await page.getByRole("button", { name: "Confirm" }).click();
  await expect(page.getByText("Pick at least one route.")).toBeVisible();
  await page.getByRole("button", { name: "Cancel" }).click();

  await page.getByLabel("Chat: ask AURA").check();
  await page.getByLabel("Requests per minute").fill("601");
  await page.getByRole("button", { name: "Issue key" }).click();
  await page.getByLabel("Type issue").fill("issue");
  await page.getByRole("button", { name: "Confirm" }).click();
  await expect(page.getByText("The rate must be a whole number from 1 to 600.")).toBeVisible();

  expect((await ops(request)).issued_tokens).toEqual([]);
});

test("revoking a key asks for its name, then shows it revoked with no further action", async ({ page }) => {
  await openKeys(page);
  const row = page.getByTestId("service-key-flame-in-freefall");

  await row.getByRole("button", { name: "Revoke the key flame-in-freefall" }).click();
  await page.getByRole("button", { name: "Cancel" }).click();
  await expect(row.getByText("Active")).toBeVisible();

  await row.getByRole("button", { name: "Revoke the key flame-in-freefall" }).click();
  await page.getByLabel("Type flame-in-freefall").fill("flame-in-freefall");
  await page.getByRole("button", { name: "Confirm" }).click();
  await expect(page.getByRole("dialog")).toHaveCount(0);
  await expect(row.getByText("Revoked")).toBeVisible();
  await expect(row).toContainText("root@aura.ai");
  await expect(row.getByRole("button", { name: /Revoke the key/ })).toHaveCount(0);
});

test("an Admin is told the tab is for a SuperAdmin and the gateway is never asked for keys", async ({ page }) => {
  await page.goto("/login");
  await page.getByRole("button", { name: "Developer mock login" }).click();
  await expect(page.getByRole("heading", { name: "Overview", level: 1 })).toBeVisible();
  // The old address still works: it redirects to Platform > Keys.
  await page.goto("/settings/service-keys");
  await expect(page).toHaveURL(/\/platform\/keys$/);
  await expect(page.getByTestId("settings-super-only")).toBeVisible();
  await expect(page.getByTestId("service-keys-panel")).toHaveCount(0);
});

// The typed confirm word is matched with alef/hamza folded, so "اصدار" confirms "إصدار".
test("in Arabic the tab, its dialog and the one-time token panel read right to left", async ({ page, context }) => {
  await context.addCookies([{ name: "aura_console_lang", value: "ar", url: process.env.PLAYWRIGHT_BASE_URL || "http://127.0.0.1:3000" }]);
  await page.goto("/login");
  await page.getByRole("button", { name: "دخول تجريبي (SuperAdmin)" }).click();
  await expect(page.getByRole("heading", { name: "نظرة عامة", level: 1 })).toBeVisible();
  await page.goto("/platform/keys");
  await expect(page.getByRole("link", { name: "المفاتيح", exact: true })).toBeVisible();
  await expect(page.getByRole("heading", { name: "مفاتيح الخدمات", level: 2 })).toBeVisible();
  await expect(page.getByRole("heading", { name: "إصدار مفتاح" })).toBeVisible();
  const row = page.getByTestId("service-key-flame-in-freefall");
  await expect(row).toContainText("شغّال");
  await expect(row).toContainText("10 / دقيقة");

  await page.getByLabel("الاسم", { exact: true }).fill("arabic-bot");
  await page.getByRole("button", { name: "إصدار المفتاح" }).click();
  await page.getByLabel("اكتب إصدار").fill("اصدار");
  await page.getByRole("button", { name: "تأكيد" }).click();
  await expect(page.getByTestId("service-key-token")).toBeVisible();
  await expect(page.getByText("دي المرة الوحيدة اللي بيظهر فيها")).toBeVisible();
  await expect(page.locator("html")).toHaveAttribute("dir", "rtl");
});
