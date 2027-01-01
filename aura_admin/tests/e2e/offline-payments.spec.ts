import { expect, test, type APIRequestContext, type Page } from "@playwright/test";

// SaaS P1-G: the Super Admin records a payment received outside the system, adds a customer by
// email (or emails someone who has never signed in), and browses everyone who has signed in. The
// mock gateway pages customers at 3 and the directory at 3 (aura_core/api/billing.py,
// api/admin_platform.py).

const gateway = process.env.AURA_API_URL || "http://127.0.0.1:8010";

type Mock = {
  record_keys: (string | null)[];
  voided: { workspace_id: string; payment_id: string; reason: string }[];
  recorded: { workspace_id: string; method: string; amount_piastres: number; reference: string; email: string | null; seats: number }[];
  invites: string[];
};

async function mock(request: APIRequestContext): Promise<Mock> {
  return (await (await request.get(`${gateway}/__test/customer-lists`)).json()) as Mock;
}

test.beforeEach(async ({ request }) => {
  await request.post(`${gateway}/__test/reset-customers`);
});

async function openCustomers(page: Page) {
  await page.goto("/login");
  await page.getByRole("button", { name: "SuperAdmin mock login" }).click();
  await expect(page.getByText("SuperAdmin").first()).toBeVisible();
  await page.getByRole("link", { name: "People and billing" }).click();
  await page.getByRole("link", { name: "Subscriptions", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Subscriptions", level: 1 })).toBeVisible();
}

async function confirm(page: Page, word: string) {
  await page.getByLabel(`Type ${word}`).fill(word);
  await page.getByRole("button", { name: "Confirm" }).click();
}

async function fillPayment(page: Page, reference: string, method = "Vodafone Cash") {
  await page.getByLabel("Paid by").selectOption({ label: method });
  await page.getByLabel("Receipt or transfer number").fill(reference);
}

test("add a customer by email, record a Vodafone Cash payment, and see them as an offline customer", async ({ page, request }) => {
  await openCustomers(page);
  await page.getByRole("button", { name: "Add customer" }).click();
  await page.getByLabel("Customer's email").fill("amir@example.com");
  await page.getByRole("button", { name: "Find" }).click();

  // Their one workspace is chosen; the plan fits it and the amount is the list price.
  await expect(page.getByLabel("Plan")).toHaveValue("pro");
  await expect(page.getByLabel("Amount received (EGP)")).toHaveValue("150.00");
  await expect(page.getByLabel("Email the receipt to")).toHaveValue("amir@example.com");

  const review = page.getByRole("button", { name: "Review and record" });
  await expect(review).toBeDisabled(); // no receipt number yet
  await fillPayment(page, "VC-778812");
  await review.click();
  await expect(page.getByTestId("record-summary")).toContainText("pro × 1: EGP 150.00 by Vodafone Cash");
  await confirm(page, "record");

  await expect(page.getByTestId("record-done")).toContainText("Recorded. pro runs until");
  await expect(page.getByTestId("record-done")).toContainText("A receipt was emailed.");
  const row = page.getByRole("row").filter({ hasText: "Amir Personal" });
  await expect(row).toContainText("Offline");
  await expect(row).toContainText("active");
  await expect(row).toContainText("Vodafone Cash");
  await expect(row).toContainText("VC-778812");

  const sent = await mock(request);
  expect(sent.recorded).toHaveLength(1);
  expect(sent.recorded[0]).toMatchObject({ workspace_id: "ws-amir", method: "vodafone_cash", amount_piastres: 15000, reference: "VC-778812" });
  expect(sent.record_keys[0]).toBeTruthy();
});

test("any amount is accepted, and a payment can be recorded for a customer who is past due", async ({ page, request }) => {
  await openCustomers(page);
  await page.getByRole("button", { name: "Record a payment for Ali" }).click();
  await expect(page.getByLabel("Plan")).toHaveValue("pro");
  await page.getByLabel("Amount received (EGP)").fill("99.5");
  await fillPayment(page, "CASH-1", "Cash");
  await page.getByRole("button", { name: "Review and record" }).click();
  await expect(page.getByTestId("record-summary")).toContainText("EGP 99.50 by Cash");
  await confirm(page, "record");
  await expect(page.getByTestId("record-done")).toBeVisible();
  const row = page.getByRole("row").filter({ hasText: "Ali" });
  await expect(row).toContainText("active");
  await expect(row).toContainText("Offline");
  expect((await mock(request)).recorded[0]).toMatchObject({ amount_piastres: 9950, method: "cash" });
});

test("a payment older than 60 days or a bad amount cannot be submitted", async ({ page }) => {
  await openCustomers(page);
  await page.getByRole("button", { name: "Record a payment for Ali" }).click();
  await fillPayment(page, "X-1");
  const review = page.getByRole("button", { name: "Review and record" });
  await expect(review).toBeEnabled();
  await page.getByLabel("Amount received (EGP)").fill("0");
  await expect(review).toBeDisabled();
  await expect(page.getByText("Enter an amount above zero with at most two decimals.")).toBeVisible();
  await page.getByLabel("Amount received (EGP)").fill("12.345");
  await expect(review).toBeDisabled();
  await page.getByLabel("Amount received (EGP)").fill("150");
  await page.getByLabel("Paid on").fill("2020-01-01");
  await expect(review).toBeDisabled();
  await expect(page.getByText("Pick a date from the last 60 days up to today.")).toBeVisible();
});

test("someone who has never signed in is offered an email to sign in, and nothing is created", async ({ page, request }) => {
  await openCustomers(page);
  await page.getByRole("button", { name: "Add customer" }).click();
  await page.getByLabel("Customer's email").fill("newbie@example.com");
  await page.getByRole("button", { name: "Find" }).click();
  await expect(page.getByTestId("invite-box")).toContainText("There is no account for newbie@example.com");
  await expect(page.getByLabel("Plan")).toHaveCount(0);
  await page.getByRole("button", { name: "Email them to sign in" }).click();
  await confirm(page, "invite");
  await expect(page.getByTestId("invite-box")).toContainText("Invitation sent to newbie@example.com");
  expect((await mock(request)).invites).toEqual(["newbie@example.com"]);
});

test("the Users page lists everyone who signed in, searches, pages and opens a person", async ({ page }) => {
  await page.goto("/login");
  await page.getByRole("button", { name: "SuperAdmin mock login" }).click();
  await expect(page.getByText("SuperAdmin").first()).toBeVisible();
  await page.getByRole("link", { name: "People and billing" }).click();
  const directory = page.getByRole("region", { name: "Everyone who has signed in" });
  await expect(directory.getByRole("row").filter({ hasText: "amir@example.com" })).toBeVisible();
  // Three to a page, in email order: Mona is the fourth.
  await expect(directory.getByRole("row").filter({ hasText: "mona@example.com" })).toHaveCount(0);
  await directory.getByRole("button", { name: "Load more" }).click();
  await expect(directory.getByRole("row").filter({ hasText: "mona@example.com" })).toBeVisible();
  await expect(directory.getByRole("button", { name: "Load more" })).toHaveCount(0);

  await page.getByLabel("Search by email or name").fill("bass");
  await page.getByRole("button", { name: "Search" }).click();
  await expect(directory.getByRole("row").filter({ hasText: "amir@example.com" })).toHaveCount(0);
  await directory.getByRole("button", { name: "Open bassem@example.com" }).click();
  await expect(page.getByTestId("user-card")).toContainText("bassem@example.com");
});

test("the Users lookup offers to email someone who has no account", async ({ page, request }) => {
  await page.goto("/login");
  await page.getByRole("button", { name: "SuperAdmin mock login" }).click();
  await page.getByRole("link", { name: "People and billing" }).click();
  await page.getByLabel("Email they sign in with").fill("ghost@example.com");
  await page.getByRole("button", { name: "Find", exact: true }).click();
  await expect(page.getByTestId("invite-box")).toContainText("ghost@example.com");
  await page.getByRole("button", { name: "Email them to sign in" }).click();
  await confirm(page, "invite");
  await expect(page.getByTestId("invite-box")).toContainText("Invitation sent");
  expect((await mock(request)).invites).toContain("ghost@example.com");
});

test("a payment entered by mistake can be voided, with a reason, and the customer goes back to expired", async ({ page, request }) => {
  await openCustomers(page);
  await page.getByRole("button", { name: "Record a payment for Ali" }).click();
  await fillPayment(page, "WRONG-1", "Cash");
  await page.getByRole("button", { name: "Review and record" }).click();
  await confirm(page, "record");
  await expect(page.getByTestId("record-done")).toBeVisible();
  const row = page.getByRole("row").filter({ hasText: "Ali" });
  await expect(row).toContainText("active");

  await page.getByRole("button", { name: "Void the recorded payment for Ali" }).click();
  // No reason: said in words, nothing sent.
  await page.getByLabel("Type void").fill("void");
  await page.getByRole("button", { name: "Confirm" }).click();
  await expect(page.getByText("Say why, in a few words.")).toBeVisible();
  expect((await mock(request)).voided).toEqual([]);

  await page.getByLabel("Why is it being voided?").fill("typed the wrong customer");
  await page.getByRole("button", { name: "Confirm" }).click();
  await expect(row).toContainText("expired");
  await expect(row).toContainText("refunded");
  await expect(page.getByRole("button", { name: "Void the recorded payment for Ali" })).toHaveCount(0);
  expect((await mock(request)).voided).toMatchObject([{ reason: "typed the wrong customer" }]);
});
