import { expect, test, type Page } from "@playwright/test";

// The Engineer page (ENG-A01; Health > Engineer activity since 2026-12-13): runs across users, workspace states and connected desktop apps,
// a window switch, the empty and "workspaces off" states, and a failed load.

async function openEngineer(page: Page, who = "SuperAdmin mock login") {
  await page.goto("/login");
  await page.getByRole("button", { name: who }).click();
  await expect(page.getByRole("heading", { name: "Overview", level: 1 })).toBeVisible();
  await page.getByRole("link", { name: "Engineer activity" }).click();
  await expect(page).toHaveURL(/\/health\/engineer$/);
  await expect(page.getByRole("heading", { name: "Engineer", level: 1 })).toBeVisible();
}

test("totals, recent calls, tools, workspaces and desktop apps", async ({ page }) => {
  await openEngineer(page);
  await expect(page.getByText("1 people, 2 computers")).toBeVisible();

  const recent = page.getByRole("table", { name: "Recent tool calls" });
  const rows = recent.getByRole("row");
  await expect(rows).toHaveCount(4); // header + 3, newest first
  await expect(rows.nth(1)).toContainText("edit_file");
  await expect(rows.nth(1)).toContainText("Waiting");
  await expect(rows.nth(2)).toContainText("Failed");
  await expect(rows.nth(3)).toContainText("Succeeded");

  await expect(page.getByRole("list", { name: "By tool" })).toContainText("run_command");

  const workspaces = page.getByRole("table", { name: "Server workspaces" });
  await expect(workspaces.getByRole("row")).toHaveCount(3);
  await expect(workspaces).toContainText("acme/api");
  await expect(workspaces).toContainText("Running");
  await expect(workspaces).toContainText("Stopped");
});

test("an Admin, not only a Super Admin, can open it", async ({ page }) => {
  await openEngineer(page, "Developer mock login");
  await expect(page.getByRole("table", { name: "Recent tool calls" }).getByRole("row")).toHaveCount(4);
});

test("a quiet window says so, and says when server workspaces are off", async ({ page }) => {
  await openEngineer(page);
  // While `next dev` is still putting the page together, a click can land and be forgotten.
  await expect(async () => {
    await page.getByRole("button", { name: "7 days" }).click();
    await expect(page.getByRole("button", { name: "7 days" })).toHaveAttribute("aria-pressed", "true", { timeout: 1_000 });
  }).toPass({ timeout: 15_000 });
  await expect(page.getByText("No Engineer tool calls in this window.").first()).toBeVisible();
  await expect(page.getByText(/Server workspaces are turned off/)).toBeVisible();
  await expect(page.getByText("No server workspaces.")).toBeVisible();
});

test("a failed load shows an alert, and a later good load clears it", async ({ page }) => {
  await openEngineer(page);
  await page.getByRole("button", { name: "30 days" }).click();
  const alert = page.getByRole("alert").filter({ hasText: "the run store is unavailable" });
  await expect(alert).toBeVisible();
  await page.getByRole("button", { name: "24 hours" }).click();
  await expect(alert).toHaveCount(0);
});
