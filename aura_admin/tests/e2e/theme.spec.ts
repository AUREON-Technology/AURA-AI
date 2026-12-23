import { expect, test, type Page } from "@playwright/test";

// UX-17: the header's theme switch walks device → light → dark → device, survives a reload (the
// root layout renders <html data-theme> from the cookie), and the chosen theme wins over the
// device setting. This browser reports a dark device, so "light" is the case that proves it.

test.use({ colorScheme: "dark" });

const scheme = (page: Page) =>
  page.evaluate(() => getComputedStyle(document.documentElement).colorScheme);

test("the theme switch overrides the device setting and is remembered", async ({ page }) => {
  await page.goto("/login");
  await page.getByRole("button", { name: "SuperAdmin mock login" }).click();
  await expect(page).not.toHaveURL(/\/login/);

  const toggle = page.getByTestId("theme-toggle");
  await expect(toggle).toHaveAttribute("data-theme-choice", "system");
  expect(await scheme(page)).toBe("dark");

  // Signing in loads the page afresh, and a click that lands before hydration (slow under `next dev`)
  // does nothing, so click again while the choice is still the server-rendered one. After the reload
  // below no retry is needed: the button reads "light" only once it is hydrated.
  await expect(async () => {
    if ((await toggle.getAttribute("data-theme-choice")) === "system") {
      await toggle.click();
    }
    await expect(toggle).toHaveAttribute("data-theme-choice", "light", { timeout: 1_000 });
  }).toPass({ timeout: 20_000 });
  await expect(page.locator("html")).toHaveAttribute("data-theme", "light");
  expect(await scheme(page)).toBe("light");

  await page.reload();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "light");
  await expect(page.getByTestId("theme-toggle")).toHaveAttribute("data-theme-choice", "light");

  await page.getByTestId("theme-toggle").click();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
  await page.getByTestId("theme-toggle").click();
  await expect(page.locator("html")).not.toHaveAttribute("data-theme", /.+/);
  expect(await scheme(page)).toBe("dark");
});
