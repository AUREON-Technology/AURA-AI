import { expect, test, type Page } from "@playwright/test";

// Generated media (ADR-084, docs/plans/generated-media_plan.md): a Super Admin sees what is on and
// why the rest is off, each plan's monthly allowance, this month's use and the reports.

async function signInAs(page: Page, button: string) {
  await page.goto("/login");
  await page.getByRole("button", { name: button }).click();
  await expect(page.getByRole("heading", { name: "Overview", level: 1 })).toBeVisible();
}

test("a Super Admin opens Generated media and sees the switches, plans, month and reports", async ({ page }) => {
  await signInAs(page, "SuperAdmin mock login");
  await page.goto("/ai/tools");
  await page.getByRole("navigation", { name: "AI stack tabs" }).getByRole("link", { name: "Generated media" }).click();
  await expect(page).toHaveURL(/\/ai\/generated-media$/);
  await expect(page.getByRole("heading", { name: "Generated media", level: 1 })).toBeVisible();

  const files = page.getByTestId("media-switch-files");
  await expect(files).toContainText("Files and charts");
  await expect(files).toContainText("On");
  const images = page.getByTestId("media-switch-images");
  await expect(images).toContainText("Off");
  await expect(images).toContainText("AURA_ALLOW_IMAGE_INFERENCE");
  // Code files and videos share one tile, and one reason when both give the same.
  const code = page.getByTestId("media-switch-code_files");
  await expect(code).toContainText("Code files and made videos");
  await expect(code).toContainText("Off");
  await expect(code.getByText("AURA_GENERATED_MEDIA_SANDBOX_ENABLED", { exact: false })).toHaveCount(1);
  await expect(page.getByTestId("media-switch-ai_video")).toContainText("Not built");

  const free = page.getByTestId("media-plan-free");
  await expect(free).toContainText("100 MB");
  await expect(free).toContainText("Kept 30 days");
  await expect(page.getByTestId("media-plan-pro")).toContainText("Until deleted");
  await expect(page.getByTestId("media-plan-team")).toContainText("No limit");

  const month = page.getByTestId("media-month");
  await expect(month).toContainText("1,234");
  await expect(page.getByTestId("media-image-cost")).toHaveText("$0.42 image cost");
  await expect(month).toContainText("1.5 MB");

  await expect(page.getByTestId("media-report-rep-1")).toContainText("Report");
  await expect(page.getByTestId("media-report-rep-1")).toContainText("file-9f2c");
  await expect(page.getByTestId("media-report-rep-2")).toContainText("Refusal");
});

test("an Admin has no Generated media tab and the page says it is Super Admin only", async ({ page }) => {
  await signInAs(page, "Developer mock login");
  await page.goto("/ai/generated-media");
  await expect(page.getByTestId("settings-super-only")).toBeVisible();
  await expect(page.getByTestId("generated-media")).toHaveCount(0);
});
