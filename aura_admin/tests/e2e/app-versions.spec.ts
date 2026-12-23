import { expect, test } from "@playwright/test";

// 2026-12-21: a Super Admin sets the lowest installed app build each platform may use, and clears it.

async function signInAs(page: import("@playwright/test").Page, button: string) {
  await page.goto("/login");
  await page.getByRole("button", { name: button }).click();
  await expect(page.getByRole("heading", { name: "Overview", level: 1 })).toBeVisible();
}

async function confirmWord(page: import("@playwright/test").Page, word: string) {
  await page.getByLabel(`Type ${word}`).fill(word);
  await page.getByRole("button", { name: "Confirm" }).click();
}

test("a Super Admin sets a minimum build, sees the environment default, and clears it", async ({ page }) => {
  await signInAs(page, "SuperAdmin mock login");
  await page.goto("/platform/app-versions");
  await expect(page.getByRole("heading", { name: "Minimum app build" })).toBeVisible();

  const android = page.getByTestId("app-versions-android");
  const windows = page.getByTestId("app-versions-windows");
  await expect(android.getByTestId("app-versions-source")).toHaveText("No minimum");
  await expect(windows.getByTestId("app-versions-source")).toHaveText("Railway variable: 30");
  await expect(windows).toContainText("AURA_CLIENT_MIN_BUILD_WINDOWS");
  await expect(page.getByRole("button", { name: "Save" })).toBeDisabled();

  await page.getByLabel("Minimum build for Android").fill("120");
  await page.getByRole("button", { name: "Save" }).click();
  await expect(page.getByTestId("app-versions-changes")).toHaveText("Android: none → 120");
  await confirmWord(page, "update");
  await expect(android.getByTestId("app-versions-source")).toHaveText("Console: 120");
  await expect(android).toContainText("root@aura.ai");
  await expect(page.getByTestId("app-versions-saved")).toContainText("30 seconds");

  await page.getByLabel("Minimum build for Android").fill("");
  await page.getByRole("button", { name: "Save" }).click();
  await expect(page.getByTestId("app-versions-changes")).toHaveText("Android: 120 → none");
  await confirmWord(page, "update");
  await expect(android.getByTestId("app-versions-source")).toHaveText("No minimum");
});

test("a build that is not a whole number cannot be saved", async ({ page }) => {
  await signInAs(page, "SuperAdmin mock login");
  await page.goto("/platform/app-versions");
  await page.getByLabel("Minimum build for iOS").fill("1.5");
  await expect(page.getByText("Enter a whole build number of 1 or more, or leave the box empty.")).toBeVisible();
  await expect(page.getByRole("button", { name: "Save" })).toBeDisabled();
});
