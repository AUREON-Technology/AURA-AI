import { expect, test } from "@playwright/test";

test("admin can reset a circuit, pin a prompt, and decide an approval", async ({ page }) => {
  await page.goto("/login");
  await page.getByRole("button", { name: "Developer mock login" }).click();
  await expect(page.getByRole("heading", { name: "Overview", level: 1 })).toBeVisible();
  await expect(page.getByTestId("insecure-banner")).toBeVisible();

  // Providers is the AI stack section's first tab.
  await page.getByRole("link", { name: "AI stack" }).click();
  await expect(page.getByRole("heading", { name: "Providers", level: 1 })).toBeVisible();
  await page.getByRole("button", { name: "Reset circuit" }).click();
  await page.locator("input").last().fill("echo");
  await page.getByRole("button", { name: "Confirm" }).click();
  await expect(page.getByTestId("reset-notice")).toContainText("on worker 4242 only");
  await expect(page.getByTestId("providers-scope")).toContainText("worker 4242");

  await page.getByRole("navigation", { name: "AI stack tabs" }).getByRole("link", { name: "Prompts" }).click();
  await page.getByRole("button", { name: "Pin 1.0.0" }).click();
  await page.locator("input").last().fill("1.0.0");
  await page.getByRole("button", { name: "Confirm" }).click();
  await expect(page.getByTestId("prompt-notice")).toContainText("all workers within ~5 s");
  await page.getByRole("button", { name: "Unpin" }).click();
  await page.locator("input").last().fill("unpin");
  await page.getByRole("button", { name: "Confirm" }).click();
  await expect(page.getByTestId("prompt-notice")).toContainText("Released the pin");

  await page.getByRole("link", { name: "Approvals" }).click();
  await page.getByRole("button", { name: "Approve" }).click();
  await page.locator("input").last().fill("approve");
  await page.getByRole("button", { name: "Confirm" }).click();
  // On this item's row: the status filter (audit A5) offers "approved" too, and approvals.spec.ts
  // may approve its own row in another worker at the same time.
  await expect(page.getByRole("row").filter({ hasText: "Promote llama canary" })).toContainText("approved");
});
