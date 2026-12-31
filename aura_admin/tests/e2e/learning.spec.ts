import { expect, test, type Page } from "@playwright/test";

// The Learning page: how answers were rated, in numbers. It used to turn people's rated chats into a
// training file; it must offer no way to do that (docs/plans/own-egyptian-model_plan.md).

async function openLearning(page: Page) {
  await page.goto("/login");
  await page.getByRole("button", { name: "SuperAdmin mock login" }).click();
  await expect(page.getByText("SuperAdmin").first()).toBeVisible();
  await page.getByRole("link", { name: "AI stack" }).click();
  await page.getByRole("link", { name: "Learning", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Learning", level: 1 })).toBeVisible();
}

test("the page shows how many answers were rated good and bad", async ({ page }) => {
  await openLearning(page);
  const main = page.locator("main");
  await expect(main).toContainText("Ratings, last 30 days");
  await expect(main).toContainText("128");
  await expect(main).toContainText("17");
  await expect(main).toContainText("People's chats are never used for training.");
});

test("nothing on the page makes, approves or exports a training file", async ({ page }) => {
  const asked: string[] = [];
  page.on("request", (request) => {
    if (request.url().includes("/admin/learning/")) asked.push(new URL(request.url()).pathname);
  });
  await openLearning(page);
  await expect(page.locator("main")).toContainText("128");
  await expect(page.locator("main").getByRole("button")).toHaveCount(0);
  await expect(page.locator("main").getByRole("table")).toHaveCount(0);
  expect(asked.length).toBeGreaterThan(0);
  expect(asked.every((path) => path.endsWith("/admin/learning/ratings"))).toBe(true);
});
