import { expect, test } from "@playwright/test";

// ADM-14: an unknown address showed Next's default English 404 page; now the console's own, with a
// way back to Overview. ADM-22: the step-up callback rendered nothing, so a window it could not
// close stayed blank.

test("an unknown address answers 404 with the console's page and a link to the overview", async ({ page }) => {
  await page.goto("/login");
  await page.getByRole("button", { name: "Developer mock login" }).click();
  await expect(page.getByRole("heading", { name: "Overview", level: 1 })).toBeVisible();

  const response = await page.goto("/no-such-page");
  expect(response?.status()).toBe(404);
  await expect(page.getByTestId("not-found")).toBeVisible();
  await expect(page.getByRole("heading", { name: "This page does not exist", level: 1 })).toBeVisible();

  await page.getByRole("link", { name: "Go to the overview" }).click();
  await expect(page.getByRole("heading", { name: "Overview", level: 1 })).toBeVisible();
});

test("signed out, the 404 page shows nothing else, and its link leads to the login page", async ({ page }) => {
  const response = await page.goto("/still-no-such-page");
  expect(response?.status()).toBe(404);
  await expect(page.getByRole("heading", { name: "This page does not exist", level: 1 })).toBeVisible();
  await page.getByRole("link", { name: "Go to the overview" }).click();
  await expect(page).toHaveURL(/\/login$/);
});

test("the step-up callback opened on its own says so and drops the token from the address", async ({ page }) => {
  await page.goto("/step-up/callback#id_token=not-for-anyone");
  await expect(page.getByTestId("step-up-message")).toContainText("was not opened by the console");
  expect(new URL(page.url()).hash).toBe("");
});

test("the step-up callback hands the token to the window that opened it", async ({ page, context }) => {
  await page.goto("/login");
  const received = page.evaluate(
    () =>
      new Promise<unknown>((resolve) => {
        window.addEventListener("message", (event) => {
          if (event.origin === window.location.origin) resolve(event.data);
        });
      }),
  );
  const popupOpened = context.waitForEvent("page");
  await page.evaluate(() => {
    window.open("/step-up/callback#id_token=tok-1", "aura-step-up", "popup,width=480,height=640");
  });
  const popup = await popupOpened;
  expect(await received).toEqual({ type: "aura-step-up", idToken: "tok-1" });
  await popup.waitForEvent("close");
});
