import { expect, test, type Page } from "@playwright/test";

// System care (ADR-093): a Super Admin starts a look, edits its schedule, and reads what was found.

const gateway = process.env.AURA_API_URL || "http://127.0.0.1:8010";

test.beforeEach(async ({ request }) => {
  await request.post(`${gateway}/__test/reset-care`);
});

async function signInAs(page: Page, button: string) {
  await page.goto("/login");
  await page.getByRole("button", { name: button }).click();
  await expect(page.getByRole("heading", { name: "Overview", level: 1 })).toBeVisible();
}

test("the button starts one look and its result appears", async ({ page }) => {
  await signInAs(page, "SuperAdmin mock login");
  await page.goto("/care");
  const card = page.getByTestId("care-analysis");
  await expect(card.getByTestId("care-rule")).toHaveText(/^Every day at 12:30\sAM$/);
  await card.getByRole("button", { name: "Analysis & Fix now" }).click();
  await expect(card.getByRole("button", { name: /Starting|Looking/ })).toBeDisabled();
  const row = page.getByTestId("care-run").first();
  await expect(row).toContainText("Finished", { timeout: 20_000 });
  await expect(row).toContainText("The button");
  await expect(row).toContainText("New faults: 1. Back again: 0. Could not read: failed requests.");
  await expect(card.getByRole("button", { name: "Analysis & Fix now" })).toBeEnabled();
  await expect(page.getByTestId("care-upgrade")).toContainText("It is not built yet.");
});

test("the schedule is edited by the week and by a custom gap, with the next runs shown", async ({ page }) => {
  await signInAs(page, "SuperAdmin mock login");
  await page.goto("/care");
  const rule = page.getByTestId("care-rule");
  const editor = page.getByTestId("care-schedule-editor");

  await page.getByRole("button", { name: "Edit schedule" }).click();
  await editor.getByRole("button", { name: "Week", exact: true }).click();
  await editor.getByLabel("Day of the week").selectOption("6");
  await editor.getByLabel("Time", { exact: true }).fill("21:15");
  await expect(page.getByTestId("care-next-runs")).toContainText("Mon, Jan 4");
  await editor.getByRole("button", { name: "Save schedule" }).click();
  await expect(rule).toHaveText(/^Sunday at 9:15\sPM$/);

  await page.getByRole("button", { name: "Edit schedule" }).click();
  await expect(editor.getByRole("button", { name: "Week", exact: true })).toHaveAttribute("aria-pressed", "true");
  await editor.getByRole("button", { name: "Custom", exact: true }).click();
  await editor.getByRole("combobox").selectOption("every");
  await editor.getByLabel("Every", { exact: true }).fill("0");
  await expect(editor.getByRole("button", { name: "Save schedule" })).toBeDisabled();
  await editor.getByLabel("Every", { exact: true }).fill("3");
  await expect(page.getByTestId("care-next-runs")).toContainText("Sat, Jan 2");
  await editor.getByRole("button", { name: "Save schedule" }).click();
  await expect(rule).toHaveText("Once every 3 days");

  await page.getByRole("button", { name: "Pause schedule" }).click();
  await expect(page.getByText("Paused. The button still works.")).toBeVisible();
  await page.getByRole("button", { name: "Resume schedule" }).click();
  await expect(page.getByText("Paused. The button still works.")).toHaveCount(0);
});

test("a fault is set aside with a reason and opened again", async ({ page }) => {
  await signInAs(page, "SuperAdmin mock login");
  await page.goto("/care/faults");
  const faults = page.getByTestId("care-fault");
  await expect(faults).toHaveCount(3);
  const first = faults.filter({ hasText: "TimeoutError" });
  await expect(first).toContainText("High");
  await expect(first).toContainText("AI models and cost / Choosing a model");
  await first.getByText("Details").click();
  await expect(first.getByText("aura_core/llm/router.py in complete")).toBeVisible();

  await first.getByRole("button", { name: "Leave it" }).click();
  await page.getByLabel("Why (optional)").fill("known, waiting for a release");
  await page.getByRole("dialog").getByRole("button", { name: "Leave it" }).click();
  await expect(faults).toHaveCount(2);

  await page.getByRole("button", { name: "Set aside", exact: true }).click();
  await expect(faults).toContainText("You said: known, waiting for a release");
  await faults.getByRole("button", { name: "Open again" }).click();
  await expect(page.getByText("You have not set any fault aside.")).toBeVisible();
});

test("a known fault reads in plain words, and harmless notes are counted beside the list", async ({ page }) => {
  await signInAs(page, "SuperAdmin mock login");
  await page.goto("/care/faults");
  const check = page.getByTestId("care-fault").filter({ hasText: "GitHub check fails: assurance-nightly" });
  await expect(check).toContainText("Its AI answers come from a small test model");
  await expect(check).toContainText("Last ran on");
  await expect(check).not.toContainText("Seen 20 times");
  await expect(page.getByTestId("care-notes-line")).toContainText("that are not in this list: 2. They came 300 times");
  await page.getByRole("button", { name: "See them" }).click();
  await expect(page.getByTestId("care-note")).toHaveCount(2);
  await expect(page.getByTestId("care-note").first()).toContainText("287");
  await expect(page.getByTestId("care-note").last()).toContainText("AURA-Admin, AURA-Web");
  await page.getByRole("button", { name: "Back to the faults" }).click();
  await expect(page.getByTestId("care-fault")).toHaveCount(3);
});

test("the map shows each part and what has no place yet", async ({ page }) => {
  await signInAs(page, "SuperAdmin mock login");
  await page.goto("/care/map");
  await expect(page.getByTestId("care-map-line")).toContainText("AURA has 1 modules and 2 parts.");
  await expect(page.getByTestId("care-module")).toContainText("Choosing a model");
  await expect(page.getByTestId("care-unplaced")).toContainText("new_thing.py");
});

test("an Admin sees one line and the page calls nothing", async ({ page }) => {
  await signInAs(page, "Developer mock login");
  const calls: string[] = [];
  page.on("request", (request) => { if (request.url().includes("/admin/care")) calls.push(request.url()); });
  await page.goto("/care");
  await expect(page.getByTestId("settings-super-only")).toBeVisible();
  expect(calls).toEqual([]);
});

test("the pages read in Egyptian Arabic, right to left", async ({ page }) => {
  await signInAs(page, "SuperAdmin mock login");
  await page.context().addCookies([{ name: "aura_console_lang", value: "ar", url: process.env.PLAYWRIGHT_BASE_URL || "http://127.0.0.1:3000" }]);
  await page.goto("/care");
  await expect(page.locator("html")).toHaveAttribute("dir", "rtl");
  await expect(page.getByRole("heading", { name: "العناية بالنظام", level: 1 })).toBeVisible();
  await expect(page.getByRole("button", { name: "ابدأ التحليل والإصلاح دلوقتي" })).toBeVisible();
  await page.goto("/care/faults");
  await expect(page.getByTestId("care-fault").last()).toContainText("اختبار على GitHub بيفشل: assurance-nightly");
  await page.goto("/care/map");
  await expect(page.getByTestId("care-module")).toContainText("اختيار الموديل");
});
