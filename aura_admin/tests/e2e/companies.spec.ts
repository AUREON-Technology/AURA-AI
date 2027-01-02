import { expect, test, type APIRequestContext, type Page } from "@playwright/test";

// One company in AURA (ADR-094, docs/plans/one-company_plan.md): the Companies page, one company's
// page, the two dialogs, and the email lists of the systems that have no company. The mock gateway holds
// three teams (VELVET, Company B, Company C) and two connected systems: `velvet` (one address on its
// list) and `p0`, "Original project" (state legacy). Nothing is attached at the start.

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
  await expect(page).not.toHaveURL(/\/login/);
  await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
}

async function confirm(page: Page, word: string) {
  await page.getByLabel(`Type ${word}`).fill(word);
  await page.getByRole("button", { name: "Confirm" }).click();
}

const team = (page: Page, name: string) => page.getByTestId("companies").getByRole("row").filter({ hasText: name });
const loose = (page: Page, name: string) => page.getByTestId("loose-systems").getByRole("row").filter({ hasText: name });

/** One of the three lists in the Connect dialog, by its heading. */
const list = (page: Page, title: string) =>
  page.getByTestId("access-change").locator("div").filter({ has: page.getByRole("heading", { name: title }) });

/** Give the velvet system to the VELVET team from the Companies page. */
async function connect(page: Page) {
  await page.goto("/companies");
  await loose(page, "velvet").getByRole("button", { name: "Give VELVET a company" }).click();
  await expect(page.getByTestId("access-change")).toBeVisible();
  await page.getByRole("button", { name: "Connect", exact: true }).click();
  await expect(page.getByTestId("factory-notice")).toHaveText("VELVET has its company now.");
}

test("switching system changes which one every Sources call is made for", async ({ page }) => {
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

  // The legacy system is in the list, marked as such.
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

test("the Sources tab opens the company that was just open, and the page and its form name it", async ({ page }) => {
  await signIn(page);
  await connect(page);
  // Another system was used last, as on the day VELVET's database nearly went to the original project.
  await page.goto("/adaptation");
  await page.getByTestId("company-switcher").selectOption("p0");
  await expect(page.getByRole("heading", { name: "Original project's sources", level: 1 })).toBeVisible();

  await page.goto("/companies/ws-velvet");
  await expect(page.getByTestId("company-system")).toContainText("Owner and Admins");
  await page.getByRole("link", { name: "Sources", exact: true }).click();
  await expect(page.getByRole("heading", { name: "VELVET's sources", level: 1 })).toBeVisible();
  await expect(page.getByText("VELVET database")).toBeVisible();
  await expect(page.getByText("Legacy database")).toHaveCount(0);
  await page.getByRole("button", { name: "Add source" }).click();
  await expect(page.getByRole("dialog", { name: "Add a source to VELVET" })).toBeVisible();
});

test("Companies lists every team with its plan, people and state, and the systems that have none", async ({ page }) => {
  await signIn(page);
  await page.goto("/companies");
  await expect(page.getByRole("heading", { name: "Companies", level: 1 })).toBeVisible();
  await expect(team(page, "mona@example.com")).toContainText("3 of 5");
  await expect(team(page, "mona@example.com")).toContainText("310");
  await expect(team(page, "mona@example.com")).toContainText("Nothing");
  await expect(team(page, "Company B")).toContainText("Over its seats");
  // Free does not pool messages over a team, so there is no number to show.
  await expect(team(page, "Company C")).toContainText("Each person's own");

  await expect(loose(page, "velvet")).toContainText("1 person");
  await expect(loose(page, "p0")).toContainText("Stays as it is");
  await expect(loose(page, "p0").getByRole("button", { name: /a company$/ })).toHaveCount(0);

  await page.getByRole("searchbox").fill("bassem@");
  await page.getByRole("button", { name: "Search", exact: true }).click();
  await expect(team(page, "Company B")).toBeVisible();
  await expect(team(page, "Company C")).toHaveCount(0);
});

test("connecting shows who keeps, loses and gains access first, and then counts", async ({ page, request }) => {
  await signIn(page);
  await page.goto("/companies");
  await loose(page, "velvet").getByRole("button", { name: "Give VELVET a company" }).click();
  await page.getByRole("dialog").getByRole("combobox").selectOption({ label: "VELVET" });
  await expect(list(page, "Loses access")).toContainText("buyer@example.com");
  await expect(list(page, "Gains access")).toContainText("mona@example.com · Owner");
  await expect(list(page, "Gains access")).not.toContainText("dina@example.com");
  await expect(list(page, "Keeps access")).toContainText("Nobody");
  await expect(page.getByText("You aren't in this company, so you lose access too.")).toBeVisible();
  // The other choice is a different list.
  await page.getByLabel(/^Everyone in the company/).check();
  await expect(list(page, "Gains access")).toContainText("dina@example.com · Member");
  await page.getByLabel(/^Owner and Admins/).check();
  await expect(list(page, "Gains access")).not.toContainText("dina@example.com");
  expect(await writes(request)).toEqual([]);

  await page.getByRole("button", { name: "Connect", exact: true }).click();
  await expect(page.getByTestId("factory-notice")).toHaveText("VELVET has its company now.");
  await expect(loose(page, "velvet")).toHaveCount(0);
  expect(await writes(request)).toEqual(["PUT velvet/team ws-velvet admins"]);
});

test("when someone's role changes while the dialog is open, nothing happens and the new list shows", async ({ page, request }) => {
  await signIn(page);
  await page.goto("/companies");
  await loose(page, "velvet").getByRole("button", { name: "Give VELVET a company" }).click();
  await expect(list(page, "Gains access")).toContainText("amir@example.com");
  await request.post(`${gateway}/__test/promote?team=ws-velvet&email=dina@example.com`);
  await page.getByRole("button", { name: "Connect", exact: true }).click();
  await expect(page.getByText("Someone joined or left meanwhile, so nothing was changed.")).toBeVisible();
  await expect(list(page, "Gains access")).toContainText("dina@example.com · Admin");
  expect(await writes(request)).toEqual([]);
  await page.getByRole("button", { name: "Connect", exact: true }).click();
  await expect(page.getByTestId("factory-notice")).toBeVisible();
  expect(await writes(request)).toEqual(["PUT velvet/team ws-velvet admins"]);
});

test("one company's page: its system, plan and people; opened to everyone, then disconnected", async ({ page, request }) => {
  await signIn(page);
  await connect(page);
  await team(page, "mona@example.com").getByRole("link", { name: "VELVET" }).click();
  await expect(page.getByRole("heading", { name: "VELVET", level: 1 })).toBeVisible();
  const system = page.getByTestId("company-system");
  await expect(system).toContainText("Owner and Admins");
  await expect(system).toContainText("Never used");
  await expect(page.getByTestId("company-plan")).toContainText("310 of 15,000");
  await expect(page.getByTestId("company-plan")).toContainText("42 MB / 5 GB");
  const dina = page.getByTestId("company-people").getByRole("row").filter({ hasText: "dina@example.com" });
  await expect(dina).toContainText("No");

  await system.getByRole("button", { name: "Change who" }).click();
  await page.getByLabel(/^Everyone in the company/).check();
  await expect(list(page, "Gains access")).toContainText("dina@example.com");
  await page.getByRole("button", { name: "Save" }).click();
  await expect(page.getByTestId("factory-notice")).toHaveText("Who may use VELVET is changed.");
  await expect(dina).toContainText("Yes");

  await system.getByRole("button", { name: "Disconnect" }).click();
  const dialog = page.getByRole("dialog");
  await expect(list(page, "Gains access")).toContainText("buyer@example.com");
  await expect(dialog).toContainText("You get in again too.");
  await dialog.getByRole("button", { name: "Disconnect" }).click();
  await expect(page.getByTestId("factory-notice")).toHaveText("VELVET opens by its email list again.");
  await expect(system).toContainText("Nothing is connected to this company yet.");
  expect(await writes(request)).toEqual([
    "PUT velvet/team ws-velvet admins",
    "PUT velvet/team ws-velvet everyone",
    "DELETE velvet/team",
  ]);
});

test("a key for a company's own apps is shown once, listed, and stopped", async ({ page, request }) => {
  await signIn(page);
  await page.goto("/companies/ws-velvet");
  await expect(page.getByTestId("company-plan")).toBeVisible();
  // Nothing is connected yet, so there is nothing its apps could ask.
  await expect(page.getByTestId("ask-keys")).toHaveCount(0);

  await connect(page);
  await page.goto("/companies/ws-velvet");
  const card = page.getByTestId("ask-keys");
  await expect(card).toContainText("14 of 100, and at most 20 a person");
  await expect(card).toContainText("/api/v3/blueprint/velvet/ask");
  await expect(card).toContainText("No key yet, so nobody can ask from VELVET's apps.");

  await card.getByRole("button", { name: "Make a key" }).click();
  await confirm(page, "make");
  const token = await page.getByTestId("service-key-token").innerText();
  expect(token).toMatch(/^aurask_/);
  await expect(card).toContainText("velvet-apps");
  await page.getByRole("button", { name: "I have stored it, hide it" }).click();
  await expect(page.getByTestId("service-key-token")).toHaveCount(0);
  await page.reload();
  await expect(card).toContainText("velvet-apps");
  await expect(page.getByText(token)).toHaveCount(0);

  await card.getByRole("button", { name: "Stop the key velvet-apps" }).click();
  await confirm(page, "stop");
  await expect(card).toContainText("No key yet, so nobody can ask from VELVET's apps.");
  expect(await writes(request)).toEqual([
    "PUT velvet/team ws-velvet admins",
    "POST service-keys velvet-apps 10 POST /api/v3/blueprint/velvet/ask",
  ]);
});

test("a company's plan is changed from its own page", async ({ page, request }) => {
  await signIn(page);
  await page.goto("/companies/ws-c");
  await expect(page.getByTestId("company-plan")).toContainText("Each person's own");
  await page.getByRole("button", { name: "Change plan for Company C" }).click();
  await page.getByLabel("Plan", { exact: true }).selectOption("team");
  await page.getByLabel("Seats").fill("4");
  await confirm(page, "plan");
  await expect(page.getByTestId("factory-notice")).toHaveText("The plan is changed.");
  await expect(page.getByTestId("company-plan")).toContainText("Team, 4 seats");
  expect(await writes(request)).toEqual(["PUT ws-c/plan team 4"]);
});

test("New company finds its Owner first, and says when they have no account", async ({ page, request }) => {
  await signIn(page);
  await page.goto("/companies");
  await page.getByRole("button", { name: "New company" }).click();
  await page.getByRole("dialog").getByLabel("Name").fill("Acme Trading");
  await page.getByRole("dialog").getByLabel("Owner's email").fill("new.person@example.com");
  await page.getByRole("dialog").getByLabel("Owner's email").blur();
  await expect(page.getByTestId("owner-lookup")).toContainText("No AURA account with this email.");
  await expect(page.getByRole("button", { name: "Create company" })).toBeDisabled();

  await page.getByRole("dialog").getByLabel("Owner's email").fill("bassem@example.com");
  await page.getByRole("dialog").getByLabel("Owner's email").blur();
  await expect(page.getByTestId("owner-lookup")).toContainText("Found: they have an AURA account.");
  await page.getByRole("button", { name: "Create company" }).click();
  await expect(page.getByRole("heading", { name: "Acme Trading", level: 1 })).toBeVisible();
  await expect(page.getByTestId("company-people")).toContainText("bassem@example.com");
  expect(await writes(request)).toEqual(["POST teams Acme Trading bassem@example.com"]);
});

test("a system whose company was deleted lets nobody in until it gets another or its list back", async ({ page, request }) => {
  await signIn(page);
  await connect(page);
  await request.post(`${gateway}/__test/delete-team?team=ws-velvet`);
  await page.reload();
  await expect(loose(page, "velvet")).toContainText("Its company was deleted, so nobody gets in.");
  await expect(loose(page, "velvet")).toContainText("Off");
  await loose(page, "velvet").getByRole("button", { name: "Use the email list of VELVET" }).click();
  await expect(list(page, "Gains access")).toContainText("buyer@example.com");
  await page.getByRole("dialog").getByRole("button", { name: "Use the email list" }).click();
  await expect(page.getByTestId("factory-notice")).toHaveText("VELVET opens by its email list again.");
});

test("an email list still works for a system with no company, and is closed once it has one", async ({ page, request }) => {
  await signIn(page);
  await page.goto("/companies");
  await page.getByRole("link", { name: "Email list of VELVET" }).click();
  await expect(page.getByRole("heading", { name: "Email list of VELVET", level: 1 })).toBeVisible();
  await expect(page.getByRole("cell", { name: "buyer@example.com", exact: true })).toBeVisible();

  // Typed in mixed case: the address is stored, and listed, lower-cased.
  await page.getByLabel("Google email").fill("  New.Buyer@Example.com ");
  await page.getByRole("button", { name: "Add", exact: true }).click();
  await expect(page.getByTestId("factory-notice")).toHaveText("Added new.buyer@example.com.");
  await expect(page.getByRole("cell", { name: "new.buyer@example.com", exact: true })).toBeVisible();

  await page.getByRole("button", { name: "Remove new.buyer@example.com" }).click();
  await confirm(page, "remove");
  await expect(page.getByTestId("factory-notice")).toHaveText("Removed new.buyer@example.com.");
  expect(await writes(request)).toEqual(["PUT velvet/members/new.buyer@example.com", "DELETE velvet/members/new.buyer@example.com"]);

  await connect(page);
  await page.goto("/companies/lists/velvet");
  await expect(page.getByTestId("list-unused")).toContainText("VELVET decides who gets in now.");
  await expect(page.getByLabel("Google email")).toHaveCount(0);
  await expect(page.getByRole("cell", { name: "buyer@example.com", exact: true })).toBeVisible();
});

test("a new system is made, refused when its address is not valid, and turned off", async ({ page, request }) => {
  await signIn(page);
  await page.goto("/companies");
  await page.getByRole("button", { name: "New system" }).click();
  await page.getByLabel("Address").fill("Not A Slug");
  await page.getByRole("dialog").getByLabel("Name").fill("Acme shop");
  await page.getByRole("button", { name: "Create system" }).click();
  expect(await page.getByLabel("Address").evaluate((input: HTMLInputElement) => input.validity.patternMismatch)).toBe(true);
  expect(await writes(request)).toEqual([]);

  await page.getByLabel("Address").fill("acme");
  await page.getByRole("button", { name: "Create system" }).click();
  await expect(page.getByTestId("factory-notice")).toHaveText("Created Acme shop. Open Sources to add its sources.");
  await loose(page, "Acme shop").getByRole("button", { name: "Turn off Acme shop" }).click();
  await confirm(page, "turn off");
  await expect(page.getByTestId("factory-notice")).toHaveText("Acme shop is off.");
  await expect(loose(page, "Acme shop").getByRole("button", { name: "Turn on Acme shop" })).toBeVisible();
  expect(await writes(request)).toEqual(["POST companies/acme", 'PATCH companies/acme {"state":"disabled"}']);
  await page.goto("/adaptation");
  await expect(page.getByTestId("company-switcher").locator("option")).toHaveCount(3);
});

test("the old Companies and Members addresses open Companies", async ({ request }) => {
  for (const from of ["/adaptation/companies", "/adaptation/members"]) {
    const response = await request.get(from, { maxRedirects: 0 });
    expect([response.status(), response.headers()["location"]], from).toEqual([307, "/companies"]);
  }
});

test("the company screens are right to left in Arabic and do not overflow, at phone width too", async ({ page }) => {
  await page.context().addCookies([{ name: "aura_console_lang", value: "ar", url: app }]);
  await signIn(page, "دخول تجريبي (SuperAdmin)");
  for (const width of [1280, 390]) {
    await page.setViewportSize({ width, height: 844 });
    for (const [path, heading] of [
      ["/companies", "الشركات"],
      ["/companies/ws-velvet", "VELVET"],
      ["/companies/lists/velvet", "قايمة إيميلات VELVET"],
      ["/adaptation", "مصادر VELVET"],
      ["/adaptation/blueprints", "نسخ VELVET"],
    ]) {
      await page.goto(path);
      await expect(page.locator("html")).toHaveAttribute("dir", "rtl");
      await expect(page.getByRole("heading", { name: heading, level: 1 })).toBeVisible();
      await expect(page.getByRole("table").first()).toBeVisible();
      const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
      expect(overflow, `${path} at ${width}`).toBeLessThanOrEqual(0);
    }
  }
  // An email stays left to right inside the right-to-left page.
  await page.goto("/companies/lists/velvet");
  await expect(page.getByRole("cell", { name: "buyer@example.com", exact: true }).locator("span")).toHaveAttribute("dir", "ltr");
});
