import { expect, test } from "@playwright/test";

// UI-021: the console had no light-theme and no phone-width test. Light follows the browser's
// prefers-color-scheme; a pill's text colour there is the AA-safe `--*-text` token (UI-010), not
// the status colour (see tests/unit/pill-contrast.spec.ts for the ratios).

test.use({ colorScheme: "light", viewport: { width: 390, height: 844 } });

test("light theme at 390 px: pills use the AA text tokens and nothing scrolls sideways", async ({ page }) => {
  await page.goto("/login");
  await page.getByRole("button", { name: "SuperAdmin mock login" }).click();
  // Sign-in lands on Overview by a redirect in the page: reading the page or navigating before it
  // finishes fails.
  await expect(page).not.toHaveURL(/\/login/);
  await expect(page.getByText("SuperAdmin").first()).toBeVisible();

  // The words can be there a moment before the stylesheet that sets this.
  await expect.poll(() => page.evaluate(() => getComputedStyle(document.documentElement).colorScheme)).toBe("light");

  for (const path of ["/", "/history", "/ai/learning", "/people"]) {
    if (new URL(page.url()).pathname !== path) await page.goto(path);
    await expect(page.getByRole("heading", { level: 1 }).first()).toBeVisible();
    const overflow = await page.evaluate(() => ({
      scroll: document.documentElement.scrollWidth,
      client: document.documentElement.clientWidth,
    }));
    expect(overflow.scroll, `${path} scrolls sideways at 390 px`).toBeLessThanOrEqual(overflow.client);
  }

  // A chat model's "Shown" badge is the ok tone: emerald-800 in light, not #047857.
  await page.goto("/ai/chat-models");
  const badge = page.getByTestId("chat-model-sonnet").getByText("Shown", { exact: true });
  await expect(badge).toBeVisible();
  expect(await badge.evaluate((el) => getComputedStyle(el).color)).toBe("rgb(6, 95, 70)");
});
