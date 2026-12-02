import { expect, test, type Page } from "@playwright/test";

// Console fixes from docs/reports/integration-audit-2026-11-30.md, against the mock gateway.

const gateway = process.env.AURA_API_URL!;

async function loginAs(page: Page, button: string) {
  await page.goto("/login");
  await page.getByRole("button", { name: button }).click();
  await expect(page.getByRole("navigation").first()).toBeVisible();
}

async function deletes(page: Page): Promise<string[]> {
  const body = await (await page.request.get(`${gateway}/__test/source-deletes`)).json();
  return body.deletes;
}

// A3: the "retire its documents?" question was a native confirm whose Cancel still deleted the
// source (keeping the documents). The choice is now in the dialog, and closing it deletes nothing.
test("deleting a source asks in the dialog what happens to its documents, and Cancel deletes nothing", async ({
  page,
}) => {
  await loginAs(page, "SuperAdmin mock login");
  await page.getByRole("link", { name: "Knowledge" }).click();
  const row = page.getByRole("row").filter({ hasText: "old-wiki" });

  await row.getByRole("button", { name: "Delete source old-wiki" }).click();
  await page.getByRole("button", { name: "Cancel" }).click();
  await expect(page.getByRole("dialog")).toHaveCount(0);
  expect(await deletes(page)).toEqual([]);

  // Confirming without a choice is refused in the dialog, with the count.
  await row.getByRole("button", { name: "Delete source old-wiki" }).click();
  await page.getByLabel("Type old-wiki").fill("old-wiki");
  await page.getByRole("button", { name: "Confirm" }).click();
  await expect(page.getByRole("dialog")).toContainText("3 live documents");
  expect(await deletes(page)).toEqual([]);

  await page.getByLabel("Remove them from the corpus too").check();
  await page.getByRole("button", { name: "Confirm" }).click();
  // The open dialog hides the table from the accessibility tree, so wait for it to close first.
  await expect(page.getByRole("dialog")).toHaveCount(0);
  await expect(page.getByRole("row").filter({ hasText: "old-wiki" })).toHaveCount(0);
  expect(await deletes(page)).toEqual(["/api/v3/admin/sources/old-wiki?documents=retire"]);
});

// A4: any non-OK /admin/me used to redirect to the login page, so a gateway outage read as a
// sign-out (and signing in again failed too). Only 401/403 sign out now.
test("a gateway outage shows an outage page, not the login page", async ({ page }) => {
  await loginAs(page, "SuperAdmin mock login");
  // Only this session's /admin/me fails: specs in other workers share the mock gateway.
  const token = (await page.context().cookies()).find((c) => c.name === "aura_access")?.value;
  expect(token).toBeTruthy();
  await page.request.post(`${gateway}/__test/me-outage`, { data: { status: 503, token } });
  try {
    await page.goto("/");
    await expect(page.getByRole("heading", { name: "The gateway is unavailable" })).toBeVisible();
    await expect(page).not.toHaveURL(/\/login/);
  } finally {
    await page.request.post(`${gateway}/__test/me-outage`, { data: { status: null, token } });
  }
  await page.goto("/");
  await expect(page.getByRole("navigation").first()).toBeVisible();
});

// A2: a write retried after a lost answer must not apply twice. Every write a confirm dialog makes
// carries an Idempotency-Key; pressing Confirm again in the same dialog repeats it, and a new
// dialog gets a new one.
test("a confirmed write carries an idempotency key that a retry in the same dialog reuses", async ({ page }) => {
  await loginAs(page, "SuperAdmin mock login");
  await page.getByRole("link", { name: "Customers" }).click();
  const before = (await (await page.request.get(`${gateway}/__test/customer-lists`)).json()).grace_keys.length;

  await page.getByRole("button", { name: "Extend grace for Refunded Co" }).click();
  await page.getByLabel("Days of grace").fill("7");
  await page.getByLabel("Type extend").fill("extend");
  await page.getByRole("button", { name: "Confirm" }).click();
  await expect(page.getByText("this subscription's last payment was refunded")).toBeVisible();
  await page.getByRole("button", { name: "Confirm" }).click();
  await expect.poll(async () =>
    (await (await page.request.get(`${gateway}/__test/customer-lists`)).json()).grace_keys.length,
  ).toBe(before + 2);

  const keys: (string | null)[] = (await (await page.request.get(`${gateway}/__test/customer-lists`)).json()).grace_keys.slice(before);
  expect(keys[0]).toBeTruthy();
  expect(keys[1]).toBe(keys[0]);
});

// A6: a long operation answers 202 and is polled, so a proxy timeout cannot cut it off.
test("an index rebuild runs in the background and the dialog waits for its result", async ({ page }) => {
  await loginAs(page, "SuperAdmin mock login");
  await page.getByRole("link", { name: "Knowledge" }).click();
  // The sources table fills in from a fetch that runs only once the page has hydrated, so a click
  // after it has a handler. `next dev` sometimes reloads a freshly compiled route in full; a click
  // on its server-rendered button before hydration does nothing (focus, no dialog: this test
  // failed about 1 run in 4). Opening the dialog changes nothing, so retrying the click is safe.
  await expect(page.getByRole("cell", { name: "docs", exact: true })).toBeVisible();
  await expect(async () => {
    await page.getByRole("button", { name: "Rebuild" }).click();
    await expect(page.getByLabel("Type rebuild")).toBeVisible({ timeout: 2_000 });
  }).toPass({ timeout: 20_000 });
  await page.getByLabel("Type rebuild").fill("rebuild");
  await page.getByRole("button", { name: "Confirm" }).click();
  await expect(page.getByRole("dialog")).toHaveCount(0, { timeout: 20_000 });

  const body = await (await page.request.get(`${gateway}/__test/operations`)).json();
  const rebuild = body.operations.find((op: { kind: string }) => op.kind === "index_rebuild");
  expect(rebuild?.status).toBe("succeeded");
  expect(body.polls).toBeGreaterThan(0);
});
