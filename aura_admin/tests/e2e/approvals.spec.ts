import { expect, test, type Page } from "@playwright/test";

const gateway = process.env.AURA_API_URL || "http://127.0.0.1:8010";

// ADM-1: the Approve/Reject dialog named nothing, so an operator confirmed a decision without seeing
// which item it was for, and a rejection carried no reason. The dialog now shows the item's summary,
// kind and a short digest, and takes an optional reason that goes to the gateway as `note`
// (aura_core/api/admin.py ApprovalDecideRequest). The row used here, appr-conn, is a SuperAdmin kind,
// so the Admin-level specs never see its buttons.

async function signInAsSuperAdmin(page: Page) {
  await page.goto("/login");
  await page.getByRole("button", { name: "SuperAdmin mock login" }).click();
  await expect(page.getByRole("heading", { name: "Overview", level: 1 })).toBeVisible();
}

// Only this spec's row: other specs share the mock gateway and may decide appr-1 at the same time.
async function decisions(page: Page) {
  const all = (await (await page.request.get(`${gateway}/__test/approval-decisions`)).json()).decisions;
  return all.filter((decision: { id: string }) => decision.id === "appr-conn");
}

test.beforeEach(async ({ request }) => {
  await request.post(`${gateway}/__test/reset-approvals`);
});

test("the reject dialog names the item and sends the reason as the note", async ({ page }) => {
  await signInAsSuperAdmin(page);
  await page.getByRole("link", { name: "Approvals" }).click();
  await page.getByRole("button", { name: "Reject appr-conn" }).click();

  const dialog = page.getByRole("dialog", { name: "Reject “Register the CRM connector”" });
  await expect(dialog).toBeVisible();
  const item = dialog.getByTestId("approval-item");
  await expect(item).toContainText("Register the CRM connector");
  await expect(item).toContainText("connector_registration");
  // Short, with the whole digest in the title.
  await expect(item.locator("code")).toHaveText("sha256:9f2c4e1ab37d…");
  await expect(item.locator("code")).toHaveAttribute(
    "title",
    "sha256:9f2c4e1ab37d5e60c8f1aa02b4d7e9c3115f6a8d0e2b4c6d8f0a1b3c5d7e9f20",
  );

  await dialog.getByLabel("Reason (optional)").fill("  The connector asks for write scopes it does not need.  ");
  await dialog.getByLabel("Type reject").fill("reject");
  await dialog.getByRole("button", { name: "Confirm" }).click();
  await expect(dialog).toBeHidden();

  expect(await decisions(page)).toEqual([
    { id: "appr-conn", approved: false, note: "The connector asks for write scopes it does not need." },
  ]);
  const row = page.getByRole("row").filter({ hasText: "Register the CRM connector" });
  await expect(row).toContainText("rejected");
  await expect(row.getByTestId("approval-note")).toHaveText("The connector asks for write scopes it does not need.");
});

test("approving without a reason sends no note", async ({ page }) => {
  await signInAsSuperAdmin(page);
  await page.getByRole("link", { name: "Approvals" }).click();
  await page.getByRole("button", { name: "Approve appr-conn" }).click();

  const dialog = page.getByRole("dialog", { name: "Approve “Register the CRM connector”" });
  await expect(dialog.getByTestId("approval-item")).toContainText("connector_registration");
  await dialog.getByLabel("Type approve").fill("approve");
  await dialog.getByRole("button", { name: "Confirm" }).click();
  await expect(dialog).toBeHidden();

  const sent = await decisions(page);
  expect(sent).toHaveLength(1);
  expect(sent[0]).toMatchObject({ id: "appr-conn", approved: true });
  expect(sent[0].note).toBeUndefined();
  const row = page.getByRole("row").filter({ hasText: "Register the CRM connector" });
  await expect(row.getByTestId("approval-note")).toHaveCount(0);
});

test("a set of tools waiting to go live says which system it is for", async ({ page }) => {
  await signInAsSuperAdmin(page);
  await page.getByRole("link", { name: "Approvals" }).click();
  const row = page.getByRole("row").filter({ hasText: "Deploy blueprint v3" });
  await expect(row.getByTestId("approval-system")).toHaveText("For VELVET");
  await expect(row).toContainText("Tools to go live");
  await row.getByRole("button", { name: "Approve appr-bp" }).click();
  await expect(page.getByTestId("approval-item")).toContainText("For VELVET");
});
