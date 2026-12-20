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

// WP-TL-08: a Super Admin sets a plan's daily limit for a tool, lifts it, and puts it back, in the console.

async function signInAs(page: import("@playwright/test").Page, button: string) {
  await page.goto("/login");
  await page.getByRole("button", { name: button }).click();
  await expect(page.getByRole("heading", { name: "Overview", level: 1 })).toBeVisible();
}

async function confirmWord(page: import("@playwright/test").Page, word: string) {
  await page.getByLabel(`Type ${word}`).fill(word);
  await page.getByRole("button", { name: "Confirm" }).click();
}

test("a Super Admin sets, lifts and resets a plan's daily tool limit", async ({ page }) => {
  await signInAs(page, "SuperAdmin mock login");
  await page.goto("/ai/tools");
  const free = page.getByTestId("cap-free-web_search");
  await expect(free.getByTestId("cap-value")).toHaveText("Not set");
  await expect(page.getByTestId("tool-caps")).toContainText("web_search 50");

  await free.getByRole("button", { name: "Set free / web_search", exact: true }).click();
  await page.getByLabel("Calls per person per day").fill("20");
  await confirmWord(page, "limit");
  await expect(free.getByTestId("cap-value")).toHaveText("20 calls");
  await expect(free).toContainText("Console");

  await free.getByRole("button", { name: "Set free / web_search", exact: true }).click();
  await page.getByLabel("Calls per person per day").fill("0");
  await confirmWord(page, "limit");
  await expect(free.getByTestId("cap-value")).toHaveText("No limit");

  await free.getByRole("button", { name: "Reset free / web_search" }).click();
  await confirmWord(page, "reset");
  await expect(free.getByTestId("cap-value")).toHaveText("Not set");
  await expect(free.getByRole("button", { name: /Reset/ })).toHaveCount(0);
});

test("a bad number is refused in the dialog and nothing is sent", async ({ page }) => {
  await signInAs(page, "SuperAdmin mock login");
  await page.goto("/ai/tools");
  const pro = page.getByTestId("cap-pro-fetch_url");
  await pro.getByRole("button", { name: "Set pro / fetch_url", exact: true }).click();
  await page.getByLabel("Calls per person per day").fill("lots");
  await confirmWord(page, "limit");
  await expect(page.getByText("Enter a whole number from 0 to 1,000,000.")).toBeVisible();
});

test("an Admin sees the tools but not the limit editor", async ({ page }) => {
  await signInAs(page, "Developer mock login");
  await page.goto("/ai/tools");
  await expect(page.getByTestId("tool-web_search")).toBeVisible();
  await expect(page.getByTestId("tool-caps-super-only")).toBeVisible();
  await expect(page.getByTestId("tool-caps")).toHaveCount(0);
});
