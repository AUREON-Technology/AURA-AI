import { expect, test, type APIRequestContext, type Page } from "@playwright/test";

// Blueprint companies (docs/plans/blueprint-companies_plan.md, 2026-12-22): the company switcher in
// the shell, the Companies tab and the Members tab of the Project Factory. The mock gateway holds
// two companies: `velvet` (active, one member) and `p0`, "Original project" (state legacy).

const gateway = process.env.AURA_API_URL || "http://127.0.0.1:8010";
const app = process.env.PLAYWRIGHT_BASE_URL || "http://127.0.0.1:3000";

// The specs in this file share one company book on the mock gateway.
test.describe.configure({ mode: "serial" });

test.beforeEach(async ({ request }) => {
  await request.post(`${gateway}/__test/reset-companies`);
});

async function writes(request: APIRequestContext) {
  return ((await (await request.get(`${gateway}/__test/company-writes`)).json()) as { writes: string[] }).writes;
}

async function signIn(page: Page, button = "SuperAdmin mock login") {
  await page.goto("/login");
  await page.getByRole("button", { name: button }).click();
  await expect(page.getByTestId("company-switcher")).toBeVisible();
}

async function confirm(page: Page, word: string) {
  await page.getByLabel(`Type ${word}`).fill(word);
  await page.getByRole("button", { name: "Confirm" }).click();
}

test("switching company changes which company every Sources call is made for", async ({ page }) => {
  const asked: string[] = [];
  page.on("request", (request) => {
    const match = new URL(request.url()).pathname.match(/\/api\/v3\/admin\/blueprint\/([^/]+)\/connectors$/);
    if (match) asked.push(match[1]);
  });

  await signIn(page);
  await page.goto("/adaptation");
  const switcher = page.getByTestId("company-switcher");
  await expect(switcher).toHaveValue("velvet");
  await expect(page.getByText("VELVET database")).toBeVisible();
  // (`next dev` runs effects twice, so how many times it asked is not the point; who it asked for is.)
  expect([...new Set(asked)]).toEqual(["velvet"]);

  // The legacy company is in the list, marked as such.
  await expect(switcher.locator("option")).toHaveText(["VELVET", "Original project · Original"]);
  await switcher.selectOption("p0");
  await expect(page.getByText("Legacy database")).toBeVisible();
  await expect(page.getByText("VELVET database")).toHaveCount(0);
  expect([...new Set(asked)]).toEqual(["velvet", "p0"]);
  expect(asked.at(-1)).toBe("p0");

  // The choice survives a reload, and the other tabs follow it.
  await page.reload();
  await expect(page.getByTestId("company-switcher")).toHaveValue("p0");
  await expect(page.getByText("Legacy database")).toBeVisible();
});

test("a Super Admin adds a member by email and removes them again", async ({ page, request }) => {
  await signIn(page);
  await page.goto("/adaptation");
  await page.getByRole("link", { name: "Members" }).click();
  await expect(page.getByRole("heading", { name: "Members", level: 1 })).toBeVisible();
  await expect(page.getByRole("cell", { name: "buyer@example.com", exact: true })).toBeVisible();

  // Typed in mixed case: the member is stored, and listed, lower-cased.
  await page.getByLabel("Google email").fill("  New.Buyer@Example.com ");
  await page.getByRole("button", { name: "Add", exact: true }).click();
  await expect(page.getByTestId("factory-notice")).toHaveText("Added new.buyer@example.com.");
  await expect(page.getByRole("cell", { name: "new.buyer@example.com", exact: true })).toBeVisible();
  expect(await writes(request)).toEqual(["PUT velvet/members/new.buyer@example.com"]);

  await page.getByRole("button", { name: "Remove new.buyer@example.com" }).click();
  await confirm(page, "remove");
  await expect(page.getByTestId("factory-notice")).toHaveText("Removed new.buyer@example.com.");
  await expect(page.getByRole("cell", { name: "new.buyer@example.com", exact: true })).toHaveCount(0);
  await expect(page.getByRole("cell", { name: "buyer@example.com", exact: true })).toBeVisible();
  expect((await writes(request)).at(-1)).toBe("DELETE velvet/members/new.buyer@example.com");
});

test("the Members tab lists the chosen company's members, not another's", async ({ page }) => {
  await signIn(page);
  await page.goto("/adaptation/members");
  await expect(page.getByRole("cell", { name: "buyer@example.com", exact: true })).toBeVisible();
  await page.getByTestId("company-switcher").selectOption("p0");
  await expect(page.getByText("No members yet.")).toBeVisible();
  await expect(page.getByRole("cell", { name: "buyer@example.com", exact: true })).toHaveCount(0);
});

test("Companies lists both, creates one, and turns one off", async ({ page, request }) => {
  await signIn(page);
  await page.goto("/adaptation/companies");
  await expect(page.getByRole("heading", { name: "Companies", level: 1 })).toBeVisible();
  await expect(page.getByRole("row").filter({ hasText: "VELVET" })).toContainText("Active");
  await expect(page.getByRole("row").filter({ hasText: "Original project" })).toContainText("Original");

  await page.getByRole("button", { name: "New company" }).click();
  await page.getByLabel("Address").fill("acme");
  await page.getByLabel("Name").fill("Acme Trading");
  await page.getByRole("button", { name: "Create company" }).click();
  await expect(page.getByTestId("factory-notice")).toHaveText("Created Acme Trading. Pick it in the sidebar to work on it.");
  const acme = page.getByRole("row").filter({ hasText: "Acme Trading" });
  await expect(acme).toContainText("acme");
  await expect(page.getByTestId("company-switcher").locator("option")).toHaveCount(3);

  await acme.getByRole("button", { name: "Turn off Acme Trading" }).click();
  await confirm(page, "turn off");
  await expect(page.getByTestId("factory-notice")).toHaveText("Acme Trading is off.");
  await expect(acme).toContainText("Off");
  await expect(acme.getByRole("button", { name: "Turn on Acme Trading" })).toBeVisible();
  // A company that is off cannot be picked to work on.
  await expect(acme.getByRole("button", { name: "Work on Acme Trading" })).toHaveCount(0);

  expect(await writes(request)).toEqual(["POST companies/acme", 'PATCH companies/acme {"state":"disabled"}']);
});

test("an address that is not a valid slug is refused before it is sent", async ({ page, request }) => {
  await signIn(page);
  await page.goto("/adaptation/companies");
  await page.getByRole("button", { name: "New company" }).click();
  await page.getByLabel("Address").fill("Not A Slug");
  await page.getByLabel("Name").fill("Nope");
  await page.getByRole("button", { name: "Create company" }).click();
  expect(await page.getByLabel("Address").evaluate((input: HTMLInputElement) => input.validity.patternMismatch)).toBe(true);
  expect(await writes(request)).toEqual([]);
});

test("the company screens are right to left in Arabic and do not overflow", async ({ page }) => {
  await page.context().addCookies([{ name: "aura_console_lang", value: "ar", url: app }]);
  await signIn(page, "دخول تجريبي (SuperAdmin)");
  await page.goto("/adaptation/companies");
  await expect(page.locator("html")).toHaveAttribute("dir", "rtl");
  await expect(page.getByRole("heading", { name: "الشركات", level: 1 })).toBeVisible();
  await expect(page.getByRole("button", { name: "شركة جديدة" })).toBeVisible();
  await expect(page.getByTestId("company-switcher")).toBeVisible();
  await page.getByRole("link", { name: "الأعضاء" }).click();
  await expect(page.getByRole("heading", { name: "الأعضاء", level: 1 })).toBeVisible();
  await expect(page.getByRole("cell", { name: "buyer@example.com", exact: true })).toBeVisible();
  // The email stays left to right inside the right-to-left page.
  await expect(page.getByRole("cell", { name: "buyer@example.com", exact: true }).locator("span")).toHaveAttribute("dir", "ltr");
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  expect(overflow).toBeLessThanOrEqual(0);
});
