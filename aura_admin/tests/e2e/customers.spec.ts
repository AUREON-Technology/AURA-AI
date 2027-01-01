import { expect, test, type APIRequestContext, type Page } from "@playwright/test";

// SaaS P1-F3: the Customers page (People and billing > Subscriptions (named Workspaces until 2027-01-01)) and its one write, "Extend grace" (spec §5.4 "Owner tooling";
// aura_core/api/billing.py, both routes SuperAdmin-only). The mock pages at 3 rows, so its four
// customers take two pages.

const gateway = process.env.AURA_API_URL || "http://127.0.0.1:8010";

// Dates show in the browser's time zone, with its name (ADM-4); pin it so they read the same anywhere.
test.use({ timezoneId: "UTC" });

async function calls(request: APIRequestContext) {
  return (await (await request.get(`${gateway}/__test/customer-lists`)).json()) as { calls: number; grace_calls: number };
}

test.beforeEach(async ({ request }) => {
  await request.post(`${gateway}/__test/reset-customers`);
});

async function openAsSuper(page: Page) {
  await page.goto("/login");
  await page.getByRole("button", { name: "SuperAdmin mock login" }).click();
  await expect(page.getByText("SuperAdmin").first()).toBeVisible();
  await page.getByRole("link", { name: "People and billing" }).click();
  await page.getByRole("link", { name: "Subscriptions", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Subscriptions", level: 1 })).toBeVisible();
}

async function extend(page: Page, workspace: string, days: string) {
  await page.getByRole("button", { name: `Extend grace for ${workspace}` }).click();
  await page.getByLabel("Days of grace").fill(days);
  await page.getByLabel("Type extend").fill("extend");
  await page.getByRole("button", { name: "Confirm" }).click();
}

test("a SuperAdmin pages through customers and extends a past-due Fawry subscription", async ({ page }) => {
  await openAsSuper(page);
  const ali = page.getByRole("row").filter({ hasText: "Ali" });
  await expect(ali).toContainText("past_due");
  await expect(ali).toContainText("EGP 250.00");
  await expect(page.getByRole("row").filter({ hasText: "Nile Labs" })).toHaveCount(0);

  await page.getByRole("button", { name: "Load more" }).click();
  await expect(page.getByRole("row").filter({ hasText: "Nile Labs" })).toBeVisible();
  await expect(ali).toHaveCount(1);
  await expect(page.getByRole("button", { name: "Load more" })).toHaveCount(0);

  await extend(page, "Ali", "5");
  await expect(page.getByLabel("Type extend")).toHaveCount(0);
  await expect(ali.getByText("grace", { exact: true })).toBeVisible();
  await expect(ali).toContainText("Nov 23, 2026, UTC");
});

test("store and active subscriptions offer no grace action", async ({ page }) => {
  await openAsSuper(page);
  await expect(page.getByRole("row").filter({ hasText: "Mona" }).getByRole("button")).toHaveCount(0);
  await page.getByRole("button", { name: "Load more" }).click();
  // Nile Labs pays through Fawry and is up to date: it can have a payment recorded, but no grace.
  const nile = page.getByRole("row").filter({ hasText: "Nile Labs" });
  await expect(nile.getByRole("button", { name: /Extend grace/ })).toHaveCount(0);
  await expect(nile.getByRole("button", { name: /Record a payment for/ })).toHaveCount(1);
});

test("the gateway's refusal shows in the dialog and leaves the row as it was", async ({ page }) => {
  await openAsSuper(page);
  await extend(page, "Refunded Co", "7");
  await expect(page.getByText("this subscription's last payment was refunded")).toBeVisible();
  await page.getByRole("button", { name: "Cancel" }).click();
  await expect(page.getByRole("row").filter({ hasText: "Refunded Co" })).toContainText("past_due");
});

test("days outside 1-30 are refused before anything is sent", async ({ page, request }) => {
  await openAsSuper(page);
  const before = (await calls(request)).grace_calls;
  await extend(page, "Refunded Co", "31");
  const range = page.getByText("Grace must be a whole number of days from 1 to 30.");
  await expect(range).toBeVisible();
  // Reopened, the dialog starts clean, so the second refusal is this attempt's own.
  await page.getByRole("button", { name: "Cancel" }).click();
  await expect(range).toHaveCount(0);
  await extend(page, "Refunded Co", "2.5");
  await expect(range).toBeVisible();
  expect((await calls(request)).grace_calls).toBe(before);
});

// POST /admin/billing/run-cycle (aura_core/api/billing.py): Super Admin; 503 billing_unavailable
// when billing is off on the deployment. It lives here because this file owns the customer-list
// request counter that the next spec reads.
test("a SuperAdmin runs the billing cycle after confirming, and sees what it did", async ({ page, request }) => {
  await request.post(`${gateway}/__test/reset-ops?area=billing`);
  await openAsSuper(page);
  await page.getByRole("button", { name: "Run billing cycle" }).click();
  await page.getByRole("button", { name: "Cancel" }).click();
  await expect(page.getByTestId("cycle-result")).toHaveCount(0);

  await page.getByRole("button", { name: "Run billing cycle" }).click();
  await page.getByLabel("Type cycle").fill("cycle");
  await page.getByRole("button", { name: "Confirm" }).click();
  await expect(page.getByRole("dialog")).toHaveCount(0);
  await expect(page.getByTestId("cycle-result")).toHaveText(
    "Cycle finished: 2 renewals, 1 advanced, 1 expired, 0 reconciled, 0 errors.",
  );
  const { billing_cycles } = (await (await request.get(`${gateway}/__test/ops`)).json()) as {
    billing_cycles: { idempotency_key: string | null }[];
  };
  expect(billing_cycles).toHaveLength(1);
  expect(billing_cycles[0].idempotency_key).toBeTruthy();
});

test("billing that is off on the deployment is explained in the dialog", async ({ page, request }) => {
  await request.post(`${gateway}/__test/reset-ops?area=billing`);
  await request.post(`${gateway}/__test/ops-config`, { data: { billing_enabled: false } });
  try {
    await openAsSuper(page);
    await page.getByRole("button", { name: "Run billing cycle" }).click();
    await page.getByLabel("Type cycle").fill("cycle");
    await page.getByRole("button", { name: "Confirm" }).click();
    await expect(page.getByRole("dialog").getByText("billing is not enabled on this deployment")).toBeVisible();
    await expect(page.getByTestId("cycle-result")).toHaveCount(0);
  } finally {
    await request.post(`${gateway}/__test/reset-ops?area=billing`);
  }
});

test("in Arabic the billing cycle dialog and its result read in Arabic", async ({ page, request, context }) => {
  await request.post(`${gateway}/__test/reset-ops?area=billing`);
  await context.addCookies([{ name: "aura_console_lang", value: "ar", url: process.env.PLAYWRIGHT_BASE_URL || "http://127.0.0.1:3000" }]);
  await page.goto("/login");
  await page.getByRole("button", { name: "دخول تجريبي (SuperAdmin)" }).click();
  await expect(page.getByRole("heading", { name: "نظرة عامة", level: 1 })).toBeVisible();
  await page.goto("/people/workspaces");
  await page.getByRole("button", { name: "تشغيل دورة الفواتير" }).click();
  await expect(page.getByRole("dialog")).toContainText("بتشغّل المرور المجدول دلوقتي");
  await page.getByLabel("اكتب دورة").fill("دورة");
  await page.getByRole("button", { name: "تأكيد" }).click();
  await expect(page.getByTestId("cycle-result")).toContainText("الدورة خلصت: 2 تجديد");
});

test("an Admin sees why the page is empty and never asks for customers", async ({ page, request }) => {
  const before = (await calls(request)).calls;
  await page.goto("/login");
  await page.getByRole("button", { name: "Developer mock login" }).click();
  await expect(page.getByRole("heading", { name: "Overview", level: 1 })).toBeVisible();
  await page.goto("/people/workspaces");
  await expect(page.getByText("Only a SuperAdmin can see customers and their billing.")).toBeVisible();
  // Let any request the page might wrongly start arrive before counting.
  await page.waitForLoadState("networkidle");
  expect((await calls(request)).calls).toBe(before);
});
