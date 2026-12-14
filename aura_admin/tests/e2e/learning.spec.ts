import { expect, test, type Page } from "@playwright/test";

// The Learning page (UI-021: it had no spec): the curated-dataset recommendation, the fine-tune
// jobs, the typed-confirmation approval request and the ChatML export (audit A7: the export is
// JSON the page turns into a downloaded .jsonl file, not a link that opens the JSON).

async function openLearning(page: Page) {
  await page.goto("/login");
  await page.getByRole("button", { name: "SuperAdmin mock login" }).click();
  await expect(page.getByText("SuperAdmin").first()).toBeVisible();
  await page.getByRole("link", { name: "AI stack" }).click();
  await page.getByRole("link", { name: "Learning", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Learning", level: 1 })).toBeVisible();
}

test("the page shows the dataset statistics and the recommendation", async ({ page }) => {
  await openLearning(page);
  const stats = page.locator("main");
  await expect(stats).toContainText("Candidates");
  await expect(stats).toContainText("900");
  await expect(stats).toContainText("420");
  await expect(stats).toContainText("18%");
  await expect(page.getByText("recommended", { exact: true })).toBeVisible();
  await expect(page.getByText("Enough accepted examples")).toBeVisible();
  await expect(page.getByText("sha256:0123456789abcdef0123456789abcdef")).toBeVisible();
});

test("fine-tune jobs list each status", async ({ page }) => {
  await openLearning(page);
  const jobs = page.getByRole("table");
  await expect(jobs.getByRole("row").filter({ hasText: "job-1" })).toContainText("succeeded");
  await expect(jobs.getByRole("row").filter({ hasText: "job-2" })).toContainText("failed");
  await expect(jobs.getByRole("row").filter({ hasText: "job-2" })).toContainText("out of memory");
  await expect(jobs.getByRole("row").filter({ hasText: "job-3" })).toContainText("running");
  await expect(jobs.getByRole("row").filter({ hasText: "job-4" })).toContainText("queued");
});

test("requesting approval needs the typed word, then shows the pending approval", async ({ page }) => {
  await openLearning(page);
  await page.getByRole("button", { name: "Request approval" }).click();
  const dialog = page.getByRole("dialog");
  await expect(dialog).toBeVisible();
  // Confirming without the typed word is refused, and nothing is requested.
  await dialog.getByRole("button", { name: "Confirm" }).click();
  await expect(dialog.getByRole("alert")).toBeVisible();
  await expect(page.getByText("Pending approval")).toHaveCount(0);
  await dialog.getByLabel("Type request").fill("request");
  await dialog.getByRole("button", { name: "Confirm" }).click();
  await expect(page.getByText("Pending approval: apr-learning-1")).toBeVisible();
});

test("Export ChatML saves the dataset as a .jsonl file", async ({ page }) => {
  await openLearning(page);
  const download = page.waitForEvent("download");
  await page.getByRole("button", { name: "Export ChatML" }).click();
  expect((await download).suggestedFilename()).toMatch(/^aura-dataset-sha256[_:]01234\.chatml\.jsonl$/); // Chromium turns ":" into "_"
});
