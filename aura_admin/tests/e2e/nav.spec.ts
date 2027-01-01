import { expect, test, type Page } from "@playwright/test";

// The seven-section console (2026-12-13, docs/plans/simpler-admin-web-layout_plan.md): the sidebar,
// each section's tabs, the pending-approvals count on Approvals, and the redirects that keep every
// old page address working (src/lib/redirects.ts, wired in next.config.ts).

async function signIn(page: Page, button: "Developer mock login" | "SuperAdmin mock login") {
  await page.goto("/login");
  await page.getByRole("button", { name: button }).click();
  await expect(page.getByRole("heading", { name: "Overview", level: 1 })).toBeVisible();
}

/** The shell's own read of the pending list, and not the Approvals page's. */
const pendingCount = (url: URL) =>
  url.pathname.endsWith("/api/v3/admin/approvals") && url.searchParams.get("status") === "pending";

function sidebar(page: Page) {
  return page.getByRole("navigation", { name: "Sections" });
}

test("a Super Admin's sidebar has the nine sections, in order", async ({ page }) => {
  await signIn(page, "SuperAdmin mock login");
  const names = await sidebar(page).getByRole("link").allTextContents();
  expect(names.map((name) => name.replace(/\d.*$/, "").trim())).toEqual([
    "Health",
    "AI stack",
    "Knowledge",
    "Project Factory",
    "People and billing",
    "Approvals",
    "System care",
    "History",
    "Platform",
  ]);
  await expect(sidebar(page).getByRole("link", { name: "Health" })).toHaveAttribute("aria-current", "page");
});

test("an Admin has every section but System care and Platform, and only the tabs they may open", async ({ page }) => {
  await signIn(page, "Developer mock login");
  await expect(sidebar(page).getByRole("link")).toHaveCount(6);
  await expect(sidebar(page).getByRole("link", { name: "Platform" })).toHaveCount(0);

  // Health: Monitoring is a control-center page, so an Admin does not get its tab.
  const health = page.getByRole("navigation", { name: "Health tabs" });
  await expect(health.getByRole("link")).toHaveText(["Overview", "Model monitor", "Engineer activity"]);

  await sidebar(page).getByRole("link", { name: "AI stack" }).click();
  await expect(page).toHaveURL(/\/ai\/providers$/);
  const ai = page.getByRole("navigation", { name: "AI stack tabs" });
  await expect(ai.getByRole("link")).toHaveText(["Providers", "Models", "Prompts", "Tools", "Learning"]);
  await expect(ai.getByRole("link", { name: "Providers" })).toHaveAttribute("aria-current", "page");
});

test("a Super Admin's sections show all their tabs, and the active one is marked", async ({ page }) => {
  await signIn(page, "SuperAdmin mock login");
  await expect(page.getByRole("navigation", { name: "Health tabs" }).getByRole("link")).toHaveText([
    "Overview",
    "Model monitor",
    "Engineer activity",
    "Monitoring",
  ]);

  await sidebar(page).getByRole("link", { name: "People and billing" }).click();
  await expect(page).toHaveURL(/\/people$/);
  const people = page.getByRole("navigation", { name: "People and billing tabs" });
  await expect(people.getByRole("link")).toHaveText(["People", "Workspaces", "Held payments", "Payments", "Pricing", "Plan limits"]);
  await expect(people.getByRole("link", { name: "People", exact: true })).toHaveAttribute("aria-current", "page");
  await people.getByRole("link", { name: "Pricing" }).click();
  await expect(page).toHaveURL(/\/people\/pricing$/);
  await expect(people.getByRole("link", { name: "Pricing" })).toHaveAttribute("aria-current", "page");
  await expect(sidebar(page).getByRole("link", { name: "People and billing" })).toHaveAttribute("aria-current", "page");

  await sidebar(page).getByRole("link", { name: "Platform" }).click();
  await expect(page.getByRole("heading", { name: "Platform", level: 1 })).toBeVisible();
  await expect(page.getByRole("navigation", { name: "Platform tabs" }).getByRole("link")).toHaveText([
    "Overview",
    "Railway",
    "GPU Space",
    "Cloudflare",
    "Vector DB",
    "AURA settings",
    "Keys",
    "App versions",
  ]);
});

test("Approvals shows how many wait for a decision", async ({ page }) => {
  // The count is the gateway's pending list; answered here so other specs' decisions cannot move it.
  await page.route(pendingCount, (route) =>
    route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({ approvals: [{ id: "a" }, { id: "b" }, { id: "c" }] }),
    }),
  );
  await signIn(page, "Developer mock login");
  const approvals = sidebar(page).getByRole("link", { name: "Approvals" });
  await expect(approvals.getByTestId("pending-approvals")).toContainText("3");
  await expect(approvals).toHaveAccessibleName(/^Approvals\s*3 pending$/);
});

test("with nothing pending, or the count unreadable, Approvals shows no count", async ({ page }) => {
  await page.route(pendingCount, (route) =>
    route.fulfill({ status: 503, contentType: "application/json", body: JSON.stringify({ detail: "down" }) }),
  );
  await signIn(page, "Developer mock login");
  await expect(sidebar(page).getByRole("link", { name: "Approvals" })).toBeVisible();
  await expect(page.getByTestId("pending-approvals")).toHaveCount(0);
  // A failed count never signs anyone out.
  await expect(page).not.toHaveURL(/\/login/);
});

test("old addresses redirect: one-to-one moves for good, merged pages for now", async ({ request }) => {
  const moves: [string, number, string][] = [
    ["/customers", 308, "/people/workspaces"],
    ["/customers/payments?workspace=ws-ali", 308, "/people/payments?workspace=ws-ali"],
    ["/providers", 308, "/ai/providers"],
    ["/audit", 308, "/history"],
    ["/settings/keys", 308, "/platform/keys"],
    ["/access", 307, "/people"],
    ["/settings/changes", 307, "/history?source=changes"],
    ["/settings/service-keys", 307, "/platform/keys"],
  ];
  for (const [from, status, to] of moves) {
    const response = await request.get(from, { maxRedirects: 0 });
    expect(response.status(), from).toBe(status);
    expect(response.headers()["location"], from).toBe(to);
  }
});

test("signed in, an old Settings > Changes link opens History on the settings changes", async ({ page }) => {
  await signIn(page, "SuperAdmin mock login");
  await page.goto("/settings/changes");
  await expect(page).toHaveURL(/\/history\?source=changes$/);
  await expect(page.getByRole("heading", { name: "History", level: 1 })).toBeVisible();
  await expect(page.getByLabel("Source")).toHaveValue("changes");
  // The page arrives already drawn by the server, and a choice made before React takes over is lost.
  // The changes are loaded by the browser, so once they (or that there are none) show, the page is live.
  await expect(page.getByTestId("change-row").or(page.getByText("No changes yet.")).first()).toBeVisible();
  await expect(page.getByTestId("audit-row")).toHaveCount(0);

  await page.getByLabel("Source").selectOption("audit");
  await expect(page.getByTestId("audit-row").first()).toBeVisible();
  await expect(page.getByTestId("change-row")).toHaveCount(0);
});

test("an Admin's History is the audit log alone, with no source filter", async ({ page }) => {
  await signIn(page, "Developer mock login");
  await page.goto("/history?source=changes");
  await expect(page.getByRole("heading", { name: "History", level: 1 })).toBeVisible();
  await expect(page.getByLabel("Source")).toHaveCount(0);
  await expect(page.getByTestId("audit-row").first()).toBeVisible();
  await expect(page.getByTestId("change-row")).toHaveCount(0);
});
