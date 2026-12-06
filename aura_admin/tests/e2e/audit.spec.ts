import { expect, test, type Page } from "@playwright/test";

// The Audit page (UI-021: it had no spec): newest-first events, the action-prefix filter, paging
// back with `before`, the empty state and a failed load.

async function openAudit(page: Page) {
  await page.goto("/login");
  await page.getByRole("button", { name: "SuperAdmin mock login" }).click();
  await expect(page.getByText("SuperAdmin").first()).toBeVisible();
  await page.getByRole("link", { name: "Audit" }).click();
  await expect(page.getByRole("heading", { name: "Audit", level: 1 })).toBeVisible();
}

test("events list newest first with actor, role, resource and outcome", async ({ page }) => {
  await openAudit(page);
  const rows = page.getByRole("row");
  // header + first page of three
  await expect(rows).toHaveCount(4);
  await expect(rows.nth(1)).toContainText("provider.update");
  await expect(rows.nth(1)).toContainText("root@example.com");
  await expect(rows.nth(1)).toContainText("(SuperAdmin)");
  await expect(rows.nth(1)).toContainText("provider/hosted1");
  await expect(rows.nth(3)).toContainText("denied");
});

test("Load more pages back, and disappears with the oldest page", async ({ page }) => {
  await openAudit(page);
  await page.getByRole("button", { name: "Load more" }).click();
  await expect(page.getByRole("row")).toHaveCount(6);
  await expect(page.getByRole("row").filter({ hasText: "user.plan" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Load more" })).toHaveCount(0);
});

test("the action filter narrows the list by prefix", async ({ page }) => {
  await openAudit(page);
  await page.getByLabel("action prefix").fill("provider.");
  await page.getByRole("button", { name: "Filter" }).click();
  await expect(page.getByRole("row")).toHaveCount(3);
  await expect(page.getByRole("row").filter({ hasText: "prompt.pin" })).toHaveCount(0);
});

test("a filter with no match says so", async ({ page }) => {
  await openAudit(page);
  await page.getByLabel("action prefix").fill("nothing.here");
  await page.getByRole("button", { name: "Filter" }).click();
  await expect(page.getByText("No audit events match.")).toBeVisible();
});

test("a failed load shows an alert, and a later good load clears it", async ({ page }) => {
  await openAudit(page);
  await page.getByLabel("action prefix").fill("explode");
  await page.getByRole("button", { name: "Filter" }).click();
  // (Next's route announcer is also role=alert, so name the one under test.)
  const alert = page.getByRole("alert").filter({ hasText: "the audit store is unavailable" });
  await expect(alert).toBeVisible();
  await page.getByLabel("action prefix").fill("");
  await page.getByRole("button", { name: "Filter" }).click();
  await expect(alert).toHaveCount(0);
  await expect(page.getByRole("row")).toHaveCount(4);
});
