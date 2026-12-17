import { expect, test } from "@playwright/test";

// WP-TL-14 / TL-008: the console lists what the deployment can run and when a call asks the person.

test("the Tools tab shows each tool's kind and when it asks, and the optional groups", async ({ page }) => {
  await page.goto("/login");
  await page.getByRole("button", { name: "Developer mock login" }).click();
  await expect(page.getByRole("heading", { name: "Overview", level: 1 })).toBeVisible();
  await page.goto("/ai/tools");
  await expect(page.getByRole("heading", { name: "Tools", level: 1 })).toBeVisible();

  const read = page.getByTestId("tool-web_search");
  await expect(read).toContainText("Read");
  await expect(read).toContainText("Never");
  await expect(page.getByTestId("tool-create_task")).toContainText("After third-party content");
  await expect(page.getByTestId("tool-delete_note")).toContainText("Always");

  const groups = page.getByTestId("tool-groups");
  await expect(groups).toContainText("AURA_WEB_SEARCH_URL");
  await expect(groups).toContainText("web_search (off)");
  await expect(groups).toContainText("AURA_TASKS_ENABLED");
});
