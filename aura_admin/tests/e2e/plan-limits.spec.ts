import { expect, test } from "@playwright/test";

// 2026-12-20: a Super Admin sets a plan's daily, hourly and monthly limits, and puts them back.

async function signInAs(page: import("@playwright/test").Page, button: string) {
  await page.goto("/login");
  await page.getByRole("button", { name: button }).click();
  await expect(page.getByRole("heading", { name: "Overview", level: 1 })).toBeVisible();
}

async function confirmWord(page: import("@playwright/test").Page, word: string) {
  await page.getByLabel(`Type ${word}`).fill(word);
  await page.getByRole("button", { name: "Confirm" }).click();
}

test("a Super Admin changes a plan's limits, sees the preview, and goes back to the catalogue", async ({ page }) => {
  await signInAs(page, "SuperAdmin mock login");
  await page.goto("/people/plan-limits");
  await expect(page.getByRole("heading", { name: "Plan limits", level: 1 })).toBeVisible();
  await expect(page.getByTestId("plan-limits-tz")).toContainText("UTC");

  const pro = page.getByTestId("plan-limits-pro");
  await expect(pro.getByTestId("plan-limits-day")).toContainText("80 messages");
  await expect(pro.getByTestId("plan-limits-hour")).toContainText("30% (24 messages, 60,000 tokens)");
  await expect(pro).toContainText("Plan catalogue");
  await expect(page.getByTestId("plan-limits-team").getByTestId("plan-limits-day")).toContainText("80 messages per member");
  await expect(page.getByTestId("plan-limits-team").getByTestId("plan-limits-month")).toContainText("per seat");

  await pro.getByRole("button", { name: "Edit pro", exact: true }).click();
  await page.getByLabel("Messages per day").fill("100");
  await page.getByLabel("Most of the day one hour may use (%)").fill("25");
  await expect(page.getByTestId("plan-limits-preview")).toHaveText(
    "A member can send up to 25 messages in any hour and 100 a day.");
  await confirmWord(page, "limits");
  await expect(pro.getByTestId("plan-limits-day")).toContainText("100 messages");
  await expect(pro.getByTestId("plan-limits-hour")).toContainText("25% (25 messages");
  await expect(pro).toContainText("Console");

  await pro.getByRole("button", { name: "Use catalogue pro" }).click();
  await confirmWord(page, "reset");
  await expect(pro.getByTestId("plan-limits-day")).toContainText("80 messages");
  await expect(pro.getByRole("button", { name: /Use catalogue/ })).toHaveCount(0);
});

test("coding gets its own tokens, and an empty field gives them back to chat", async ({ page }) => {
  await signInAs(page, "SuperAdmin mock login");
  await page.goto("/people/plan-limits");
  const pro = page.getByTestId("plan-limits-pro");
  const coding = pro.getByTestId("plan-limits-coding");
  await expect(coding).toHaveText("Coding uses the chat tokens");
  const edit = async (value: string) => {
    await pro.getByRole("button", { name: "Edit pro", exact: true }).click();
    await page.getByLabel("Month ceiling: coding tokens per person").fill(value);
    await confirmWord(page, "limits");
  };
  await edit("500,000");
  await expect(coding).toHaveText("500,000 coding tokens per person");
  await edit("0");
  await expect(coding).toHaveText("Coding counted apart, no limit");
  await edit("");
  await expect(coding).toHaveText("Coding uses the chat tokens");
});

test("a bad figure is refused in the dialog", async ({ page }) => {
  await signInAs(page, "SuperAdmin mock login");
  await page.goto("/people/plan-limits");
  const free = page.getByTestId("plan-limits-free");
  await free.getByRole("button", { name: "Edit free", exact: true }).click();
  await page.getByLabel("Most of the day one hour may use (%)").fill("150");
  await confirmWord(page, "limits");
  await expect(page.getByText("Enter whole numbers of 0 or more, and a share from 0 to 100.")).toBeVisible();
});

test("an Admin is told only a Super Admin can change plan limits", async ({ page }) => {
  await signInAs(page, "Developer mock login");
  await page.goto("/people/plan-limits");
  await expect(page.getByText("Only a Super Admin can see or change plan limits.")).toBeVisible();
  await expect(page.getByTestId("plan-limits")).toHaveCount(0);
});
