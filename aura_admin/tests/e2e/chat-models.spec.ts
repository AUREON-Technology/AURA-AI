import { expect, test, type Page } from "@playwright/test";

// 2026-12-24: a Super Admin sets the highest prices people can pick a model at, and hides one.

async function signInAs(page: Page, button: string) {
  await page.goto("/login");
  await page.getByRole("button", { name: button }).click();
  await expect(page.getByRole("heading", { name: "Overview", level: 1 })).toBeVisible();
}

async function confirmWord(page: Page, word: string) {
  await page.getByLabel(`Type ${word}`).fill(word);
  await page.getByRole("button", { name: "Confirm" }).click();
}

test("a Super Admin sees why each model is or is not on offer, and changes the prices", async ({ page }) => {
  await signInAs(page, "SuperAdmin mock login");
  await page.goto("/ai/chat-models");
  await expect(page.getByRole("heading", { name: "Chat models", level: 1 })).toBeVisible();
  await expect(page.getByTestId("chat-models-line")).toContainText("Up to $2.00 in and $10.00 out");
  await expect(page.getByTestId("chat-models-spend-claude1")).toContainText("$0.12 of their $1.50");
  await expect(page.getByText("broken is not set up correctly")).toBeVisible();

  const opus = page.getByTestId("chat-model-claude1");
  await expect(opus).toContainText("Not shown");
  await expect(opus).toContainText("Above the highest prices");
  await expect(opus.getByRole("button")).toHaveCount(0);
  await expect(page.getByTestId("chat-model-vps")).toContainText("Kept as the last backup");
  await expect(page.getByTestId("chat-model-sonnet").getByText("Shown", { exact: true })).toBeVisible();

  await page.getByRole("button", { name: "Change the prices" }).click();
  await page.getByLabel("Highest output price (USD per million tokens)").fill("5");
  await expect(page.getByTestId("chat-models-preview")).toContainText("No longer on offer: Claude Sonnet 5.6.");
  await confirmWord(page, "prices");
  await expect(page.getByTestId("chat-models-line")).toContainText("$5.00 out");
  await expect(page.getByTestId("chat-model-sonnet")).toContainText("Above the highest prices");

  await page.getByRole("button", { name: "Change the prices" }).click();
  await page.getByLabel("Highest output price (USD per million tokens)").fill("ten");
  await confirmWord(page, "prices");
  await expect(page.getByText("Enter prices from 0 to 1000")).toBeVisible();
  await page.getByLabel("Highest output price (USD per million tokens)").fill("10");
  await page.getByRole("button", { name: "Confirm" }).click();
  await expect(page.getByTestId("chat-models-line")).toContainText("$10.00 out");
});

test("a Super Admin hides a model and shows it again", async ({ page }) => {
  await signInAs(page, "SuperAdmin mock login");
  await page.goto("/ai/chat-models");
  const haiku = page.getByTestId("chat-model-haiku");
  await haiku.getByRole("button", { name: "Hide Claude Haiku 5.5" }).click();
  await confirmWord(page, "hide");
  await expect(haiku).toContainText("Hidden here");
  await haiku.getByRole("button", { name: "Show Claude Haiku 5.5" }).click();
  await confirmWord(page, "show");
  await expect(haiku.getByText("Shown", { exact: true })).toBeVisible();
});

test("an Admin is told only a Super Admin can change the models", async ({ page }) => {
  await signInAs(page, "Developer mock login");
  await page.goto("/ai/chat-models");
  await expect(page.getByText("Only a Super Admin can see or change which models people can pick.")).toBeVisible();
  await expect(page.getByTestId("chat-models")).toHaveCount(0);
});
