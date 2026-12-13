import { expect, test, type Page } from "@playwright/test";

// WP-17 (owner decisions D-BILL-18..25): the Pricing page (People and billing > Pricing since 2026-12-13). Prices are net per month; customers pay
// net + VAT. An increase reaches existing subscribers after 30 days (they are told). Sales and
// customer discounts are 1-90% and reduce web and desktop payments only. SuperAdmin-only.

const gateway = process.env.AURA_API_URL || "http://127.0.0.1:8010";

// One pricing state in the mock: these tests take turns rather than reset it under each other.
test.describe.configure({ mode: "serial" });

test.beforeEach(async ({ request }) => {
  await request.post(`${gateway}/__test/reset-pricing`);
});

async function openAsSuper(page: Page) {
  await page.goto("/login");
  await page.getByRole("button", { name: "SuperAdmin mock login" }).click();
  await expect(page.getByText("SuperAdmin").first()).toBeVisible();
  await page.getByRole("link", { name: "People and billing" }).click();
  await page.getByRole("link", { name: "Pricing", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Pricing", level: 1 })).toBeVisible();
}

async function confirm(page: Page, word: string) {
  await page.getByLabel(`Type ${word}`).fill(word);
  await page.getByRole("button", { name: "Confirm" }).click();
  await expect(page.getByLabel(`Type ${word}`)).toHaveCount(0);
}

test("a SuperAdmin raises a price: new checkouts pay it, existing subscribers after 30 days", async ({ page }) => {
  await openAsSuper(page);
  await expect(page.getByTestId("vat-rate")).toHaveText("14%");
  await expect(page.getByTestId("gross-pro")).toHaveText("EGP 171.00"); // 150 + 14%
  await expect(page.getByTestId("store-reminder")).toBeVisible();

  await page.getByRole("button", { name: "Change the pro price" }).click();
  await page.getByLabel("Price before VAT, EGP a month").fill("200");
  await confirm(page, "change");

  await expect(page.getByTestId("gross-pro")).toHaveText("EGP 228.00");
  await expect(page.getByTestId("pricing-change")).toContainText("1 existing subscribers were told");
  // New checkouts pay 200; existing subscribers keep 150 until the notice ends.
  // (The change history lists 200 too; the plans table comes first.)
  await expect(page.getByRole("row").filter({ hasText: "EGP 200.00" }).first()).toContainText("EGP 150.00");
});

test("a bad VAT rate is refused in the dialog, not sent", async ({ page }) => {
  await openAsSuper(page);
  await page.getByRole("button", { name: "Change VAT" }).click();
  await page.getByLabel("VAT rate (%)").fill("140");
  await page.getByLabel("Type change").fill("change");
  await page.getByRole("button", { name: "Confirm" }).click();
  await expect(page.getByText("Enter a rate from 0 to 100")).toBeVisible();
});

test("a sale runs, warns about store prices, and can be canceled", async ({ page }) => {
  await openAsSuper(page);
  await page.getByRole("button", { name: "New sale" }).click();
  await page.getByLabel("Percentage off (1 to 90)").fill("25");
  const local = (d: Date) => new Date(d.getTime() - d.getTimezoneOffset() * 60000).toISOString().slice(0, 16);
  await page.getByLabel("Starts").fill(local(new Date(Date.now() - 3600_000)));
  await page.getByLabel("Ends").fill(local(new Date(Date.now() + 7 * 86400_000)));
  await confirm(page, "start");

  const sale = page.getByRole("row").filter({ hasText: "25%" });
  await expect(sale).toContainText("Running");
  await expect(page.getByTestId("store-reminder")).toContainText("Sales and discounts reduce web and desktop payments only");

  await sale.getByRole("button", { name: "Cancel sale" }).click();
  await confirm(page, "cancel");
  await expect(sale).toContainText("Canceled");
});

// ADM-4: a datetime-local value has no zone. The labels name the browser's, which is the zone the
// value is read in; what goes to the gateway is still UTC, and the table shows it back in that zone.
test.describe("in Cairo", () => {
  test.use({ timezoneId: "Africa/Cairo" });

  test("the sale window is labelled with the time zone it is read in, and sent as UTC", async ({ page }) => {
    await openAsSuper(page);
    await page.getByRole("button", { name: "New sale" }).click();
    await page.getByLabel("Percentage off (1 to 90)").fill("15");
    // The short name is the one in force at the entered moment (Egypt has summer time).
    const starts = page.getByLabel(/^Starts \(Africa\/Cairo, GMT\+\d\)$/);
    const ends = page.getByLabel(/^Ends \(Africa\/Cairo, GMT\+\d\)$/);
    await starts.fill("2030-01-10T10:00");
    await ends.fill("2030-01-20T18:30");
    await expect(page.getByText("Starts (Africa/Cairo, GMT+2)", { exact: true })).toBeVisible();
    await expect(page.getByText("Ends (Africa/Cairo, GMT+2)", { exact: true })).toBeVisible();

    const sent = page.waitForRequest(
      (request) => request.method() === "POST" && request.url().endsWith("/api/v3/admin/pricing/sales"),
    );
    await confirm(page, "start");
    const body = (await sent).postDataJSON();
    expect(body.starts_at).toBe("2030-01-10T08:00:00.000Z");
    expect(body.ends_at).toBe("2030-01-20T16:30:00.000Z");

    const sale = page.getByRole("row").filter({ hasText: "15%" });
    await expect(sale).toContainText("Jan 10, 2030, 10:00 AM GMT+2");
    await expect(sale).toContainText("Jan 20, 2030, 06:30 PM GMT+2");
  });
});

test("a 95% discount is refused; a 20% one is set and removed", async ({ page }) => {
  await openAsSuper(page);
  await page.getByLabel("Workspace ID").fill("ws-nile");
  await page.getByRole("button", { name: "Set a discount for ws-nile" }).click();
  await page.getByLabel("Percentage off (1 to 90)").fill("95");
  await page.getByLabel("Type discount").fill("discount");
  await page.getByRole("button", { name: "Confirm" }).click();
  await expect(page.getByText("Enter a whole percentage from 1 to 90")).toBeVisible();
  await page.getByLabel("Percentage off (1 to 90)").fill("20");
  await page.getByRole("button", { name: "Confirm" }).click();
  await expect(page.getByLabel("Type discount")).toHaveCount(0);

  const row = page.getByRole("row").filter({ hasText: "ws-nile" });
  await expect(row).toContainText("20%");
  await row.getByRole("button", { name: "Remove" }).click();
  await confirm(page, "remove");
  await expect(page.getByText("No customer discounts.")).toBeVisible();
});
