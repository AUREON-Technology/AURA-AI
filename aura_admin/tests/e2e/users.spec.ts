import { expect, test, type APIRequestContext, type Page } from "@playwright/test";

// The people directory (the Users page until 2026-12-13, now People and billing > People): a SuperAdmin finds a person by email and sets their role, their own monthly
// token limit, and the plan of a workspace they belong to (api/admin_platform.py lookup,
// aura_core/api/admin_plans.py). Mona has a Free personal workspace and is a member of Acme (Team).

const gateway = process.env.AURA_API_URL || "http://127.0.0.1:8010";

async function writes(request: APIRequestContext) {
  return ((await (await request.get(`${gateway}/__test/user-writes`)).json()) as { writes: Record<string, unknown>[] })
    .writes;
}

test.beforeEach(async ({ request }) => {
  await request.post(`${gateway}/__test/reset-users`);
});

async function findMona(page: Page) {
  await page.goto("/login");
  await page.getByRole("button", { name: "SuperAdmin mock login" }).click();
  await expect(page.getByText("SuperAdmin").first()).toBeVisible();
  await page.getByRole("link", { name: "People and billing" }).click();
  await expect(page.getByRole("heading", { name: "People", level: 1 })).toBeVisible();
  await page.getByLabel("Email they sign in with").fill("Mona@Example.com");
  await page.getByRole("button", { name: "Find" }).click();
  await expect(page.getByTestId("user-card")).toContainText("u-mona");
}

async function confirm(page: Page, word: string) {
  await page.getByLabel(`Type ${word}`).fill(word);
  await page.getByRole("button", { name: "Confirm" }).click();
}

test("a SuperAdmin sees a person's role, plans and tokens", async ({ page }) => {
  await findMona(page);
  await expect(page.getByTestId("user-card")).toContainText("User");
  await expect(page.getByTestId("token-limit")).toHaveText("Each workspace's plan decides.");
  const personal = page.getByRole("row").filter({ hasText: "Personal" });
  await expect(personal).toContainText("free × 1");
  await expect(personal).toContainText("1,500 of 200,000");
  await expect(personal).toContainText("the plan's limit");
  await expect(page.getByRole("row").filter({ hasText: "Acme" })).toContainText("from a subscription");
});

test("a SuperAdmin upgrades a person's personal workspace to Pro", async ({ page, request }) => {
  await findMona(page);
  await page.getByRole("button", { name: "Change plan for Personal" }).click();
  // Only plans that fit a personal workspace are offered.
  const dialog = page.getByRole("dialog");
  await expect(dialog.getByLabel("Plan", { exact: true }).locator("option")).toHaveText(["free", "pro"]);
  await dialog.getByLabel("Plan", { exact: true }).selectOption("pro");
  await confirm(page, "plan");
  const personal = page.getByRole("row").filter({ hasText: "Personal" });
  await expect(personal).toContainText("pro × 1");
  await expect(personal).toContainText("set by an operator");
  await expect(personal).toContainText("1,500 of 3,000,000");
  expect(await writes(request)).toContainEqual({ kind: "plan", workspaceId: "ws-mona", plan: "pro", seats: 1 });
});

test("seats outside the plan's range are refused before anything is sent", async ({ page, request }) => {
  await findMona(page);
  await page.getByRole("button", { name: "Change plan for Acme" }).click();
  await page.getByRole("dialog").getByLabel("Seats").fill("1");
  await confirm(page, "plan");
  await expect(page.getByText("This plan takes 2 to 50 seats.")).toBeVisible();
  expect(await writes(request)).toEqual([]);
});

test("a SuperAdmin sets a person's token limit, then returns them to the plan's", async ({ page, request }) => {
  await findMona(page);
  await page.getByRole("button", { name: "Set limit" }).click();
  await page.getByLabel("Tokens a month").fill("50,000");
  await confirm(page, "limit");
  await expect(page.getByTestId("token-limit")).toContainText("50,000 tokens a month in every workspace");
  for (const name of ["Personal", "Acme"]) {
    const row = page.getByRole("row").filter({ hasText: name });
    await expect(row).toContainText("of 50,000");
    await expect(row).toContainText("their own limit");
  }

  await page.getByRole("button", { name: "Use the plan's limit" }).click();
  await confirm(page, "limit");
  await expect(page.getByTestId("token-limit")).toHaveText("Each workspace's plan decides.");
  const sent = (await writes(request)).map((w) => w.value);
  expect(sent).toEqual([50000, null]);
});

test("a token limit that is not a whole number is refused in the console's words", async ({ page, request }) => {
  await findMona(page);
  await page.getByRole("button", { name: "Set limit" }).click();
  await page.getByLabel("Tokens a month").fill("-5");
  await confirm(page, "limit");
  await expect(page.getByText("Enter a whole number of tokens (0 for no limit).")).toBeVisible();
  expect(await writes(request)).toEqual([]);
});

test("a SuperAdmin changes a person's role", async ({ page }) => {
  await findMona(page);
  await page.getByRole("button", { name: "Change role" }).click();
  await page.getByRole("dialog").getByLabel("Role", { exact: true }).selectOption("Developer");
  await confirm(page, "role");
  await expect(page.getByTestId("user-card")).toContainText("Developer");
  await expect(page.getByTestId("user-card")).toContainText("granted by Access page");
});

test("someone who never signed in is reported, not shown as empty", async ({ page }) => {
  await page.goto("/login");
  await page.getByRole("button", { name: "SuperAdmin mock login" }).click();
  await expect(page.getByText("SuperAdmin").first()).toBeVisible();
  await page.getByRole("link", { name: "People and billing" }).click();
  await page.getByLabel("Email they sign in with").fill("ghost@example.com");
  await page.getByRole("button", { name: "Find" }).click();
  // Said in words, with the way forward: an email asking them to sign in once.
  await expect(page.getByTestId("invite-box")).toContainText("There is no account for ghost@example.com");
  await expect(page.getByRole("button", { name: "Email them to sign in" })).toBeVisible();
});

test("an Admin sees operators and roles but not the directory, and no billing tabs", async ({ page }) => {
  await page.goto("/login");
  await page.getByRole("button", { name: "Developer mock login" }).click();
  await expect(page.getByRole("heading", { name: "Overview", level: 1 })).toBeVisible();
  // The old Users address still opens the page it moved to.
  await page.goto("/users");
  await expect(page).toHaveURL(/\/people$/);
  await expect(page.getByText("Only a SuperAdmin can change people's roles, plans and token limits.")).toBeVisible();
  await expect(page.getByRole("heading", { name: "Operators and roles", level: 2 })).toBeVisible();
  await expect(page.getByRole("navigation", { name: "People and billing tabs" })).toHaveCount(0);
  await expect(page.getByRole("link", { name: "Subscriptions", exact: true })).toHaveCount(0);
});
