import { expect, test, type Page } from "@playwright/test";

// WP-11 (FR-052): a SuperAdmin reads one workspace's payment history and the payments held for a
// person, from People and billing (the Subscriptions and Held payments tabs). Both routes are read-only and SuperAdmin-only
// (aura_core/api/billing.py) and answer 503 while billing is off (WP-12). The mock pages both at
// 2 rows, and has its own state and reset, so this file never disturbs customers.spec.ts.

const gateway = process.env.AURA_API_URL || "http://127.0.0.1:8010";

// Dates show in the browser's time zone, with its name (ADM-4); pin it so they read the same anywhere.
test.use({ timezoneId: "UTC" });

test.beforeEach(async ({ request }) => {
  await request.post(`${gateway}/__test/reset-payments`);
});

async function openCustomersAsSuper(page: Page) {
  await page.goto("/login");
  await page.getByRole("button", { name: "SuperAdmin mock login" }).click();
  await expect(page.getByText("SuperAdmin").first()).toBeVisible();
  await page.getByRole("link", { name: "People and billing" }).click();
  await page.getByRole("link", { name: "Subscriptions", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Subscriptions", level: 1 })).toBeVisible();
}

test("a SuperAdmin opens a customer's payment history, newest first, and pages back", async ({ page }) => {
  await openCustomersAsSuper(page);
  await page.getByRole("link", { name: "Payments of Ali" }).click();
  await expect(page).toHaveURL(/\/people\/payments\?workspace=ws-ali$/);
  await expect(page.getByRole("heading", { name: "Payments: Ali", level: 1 })).toBeVisible();

  const rows = page.getByTestId("payment-row");
  await expect(rows).toHaveCount(2);
  const held = rows.nth(0);
  await expect(held).toContainText("pay-ali-3");
  await expect(held).toContainText("EGP 228.00");
  await expect(held).toContainText("mismatch");
  await expect(held.getByText("held", { exact: true })).toBeVisible();
  await expect(held).toContainText("Renewal");
  await expect(held).toContainText("REF-pay-ali-3");
  // paid_at is 2026-11-11T08:00Z: shown with its time and zone, not cut to the UTC date (ADM-4).
  await expect(held).toContainText("paid Nov 11, 2026");
  await expect(held).toContainText("UTC");
  // The WP-17 pricing snapshot: net, VAT and the discount that made the amount.
  await expect(held).toContainText("EGP 200.00 net + VAT EGP 28.00 (14%)");
  await expect(held).toContainText("20% off EGP 250.00");
  await expect(rows.nth(1)).toContainText("failed");
  await expect(rows.nth(1)).toContainText("not recorded");

  await page.getByRole("button", { name: "Load more" }).click();
  await expect(rows).toHaveCount(3);
  const offline = rows.nth(2);
  await expect(offline).toContainText("First payment");
  await expect(offline).toContainText("Vodafone Cash");
  await expect(offline).toContainText("VC-778812");
  await expect(page.getByRole("button", { name: "Load more" })).toHaveCount(0);

  await page.getByRole("link", { name: "Back to subscriptions" }).click();
  await expect(page.getByRole("heading", { name: "Subscriptions", level: 1 })).toBeVisible();
});

test("a workspace with no payments says so", async ({ page }) => {
  await openCustomersAsSuper(page);
  await page.getByRole("link", { name: "Payments of Mona" }).click();
  await expect(page.getByText("No payments for this workspace.")).toBeVisible();
});

test("the held-payments queue lists mismatches, reviews and credits across workspaces", async ({ page }) => {
  await openCustomersAsSuper(page);
  await page.getByRole("link", { name: "Held payments", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Held payments", level: 1 })).toBeVisible();

  const rows = page.getByTestId("held-row");
  await expect(rows).toHaveCount(2);
  await expect(rows.nth(0)).toContainText("Credited as days");
  await expect(rows.nth(0)).toContainText("Nile Labs");
  await expect(rows.nth(0)).toContainText("6 extra days on team");
  await expect(rows.nth(1)).toContainText("Amount mismatch");
  await expect(rows.nth(1)).toContainText("expected EGP 228.00, paid EGP 200.00");

  await page.getByRole("button", { name: "Load more" }).click();
  await expect(rows).toHaveCount(3);
  await expect(rows.nth(2)).toContainText("Needs review");
  await expect(rows.nth(2)).toContainText("erased workspace");
  await expect(rows.nth(2)).toContainText("workspace erased");
  await expect(rows.nth(2)).toContainText("pay-gone-1");
  await expect(page.getByRole("button", { name: "Load more" })).toHaveCount(0);

  // From the queue to the customer's own history.
  await rows.nth(1).getByRole("link", { name: "Payments of Ali" }).click();
  await expect(page.getByRole("heading", { name: "Payments: Ali", level: 1 })).toBeVisible();
  await expect(page.getByTestId("payment-row").first().getByText("held", { exact: true })).toBeVisible();
});

test("while billing is off the pages say so instead of showing nothing", async ({ page, request }) => {
  await request.post(`${gateway}/__test/payments-billing-off`);
  await openCustomersAsSuper(page);
  await page.goto("/people/held");
  await expect(page.getByText("billing is not enabled on this deployment")).toBeVisible();
  await expect(page.getByText("Nothing is held.")).toHaveCount(0);
  await page.goto("/people/payments?workspace=ws-ali");
  await expect(page.getByText("billing is not enabled on this deployment")).toBeVisible();
});

test("an operator who is not a SuperAdmin is told, and asks for nothing", async ({ page }) => {
  const asked: string[] = [];
  page.on("request", (req) => {
    if (/\/admin\/(customers\/[^/]+\/payments|billing\/held)/.test(req.url())) asked.push(req.url());
  });
  await page.goto("/login");
  await page.getByRole("button", { name: "Developer mock login" }).click();
  await expect(page.getByRole("heading", { name: "Overview", level: 1 })).toBeVisible();
  await page.goto("/people/held");
  await expect(page.getByText("Only a SuperAdmin can see customers and their billing.")).toBeVisible();
  await page.goto("/people/payments?workspace=ws-ali");
  await expect(page.getByText("Only a SuperAdmin can see customers and their billing.")).toBeVisible();
  expect(asked).toEqual([]);
});

test("in Arabic the held-payments queue reads in Arabic", async ({ page, context }) => {
  await context.addCookies([{ name: "aura_console_lang", value: "ar", url: process.env.PLAYWRIGHT_BASE_URL || "http://127.0.0.1:3000" }]);
  await page.goto("/login");
  await page.getByRole("button", { name: "دخول تجريبي (SuperAdmin)" }).click();
  await expect(page.getByRole("heading", { name: "نظرة عامة", level: 1 })).toBeVisible();
  await page.goto("/people/held");
  await expect(page.getByRole("heading", { name: "مدفوعات متعلّقة", level: 1 })).toBeVisible();
  await expect(page.getByTestId("held-row").first()).toContainText("اتحسبت أيام");
});

test("the Payments tab with no workspace asks for one and opens its history", async ({ page }) => {
  await openCustomersAsSuper(page);
  await page.getByRole("navigation", { name: "People and billing tabs" }).getByRole("link", { name: "Payments", exact: true }).click();
  await expect(page).toHaveURL(/\/people\/payments$/);
  await page.getByLabel("Workspace ID").fill("ws-ali");
  await page.getByRole("button", { name: "Show payments" }).click();
  await expect(page).toHaveURL(/\/people\/payments\?workspace=ws-ali$/);
  await expect(page.getByRole("heading", { name: "Payments: Ali", level: 1 })).toBeVisible();
});
