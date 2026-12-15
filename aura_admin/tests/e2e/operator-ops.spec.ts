import { expect, test, type APIRequestContext, type Page } from "@playwright/test";

// Operator operations that had no console page: the scorecard (Overview), the production model
// monitor (Health > Model monitor) and cloud session retention (Platform). The billing cycle is in customers.spec.ts,
// which owns the customer list's request counter.

const gateway = process.env.AURA_API_URL || "http://127.0.0.1:8010";

type Ops = {
  rebaselines: (string | null)[];
  retention_runs: { mode: string; deleted: number }[];
};

async function ops(request: APIRequestContext) {
  return (await (await request.get(`${gateway}/__test/ops`)).json()) as Ops;
}

test.beforeEach(async ({ request }) => {
  await request.post(`${gateway}/__test/reset-ops?area=operations`);
});

async function login(page: Page, button: string) {
  await page.goto("/login");
  await page.getByRole("button", { name: button }).click();
  await expect(page.getByRole("heading", { name: "Overview", level: 1 })).toBeVisible();
}

test("the Overview scorecard shows real turn figures, a window switch, the empty state and baselines", async ({ page }) => {
  await login(page, "Developer mock login");
  const card = page.getByTestId("scorecard");
  await expect(card).toContainText("212");
  await expect(card).toContainText("4.3%");
  await expect(card).toContainText("2910 ms");
  await expect(card).toContainText("$0.0004");
  await expect(page.getByTestId("scorecard-retrieval")).toContainText("retrieval_smoke");
  await expect(page.getByTestId("scorecard-retrieval")).toContainText("recall_at_5 0.82");

  await card.getByLabel("Scorecard window").selectOption({ label: "Last 7 days" });
  await expect(card).toContainText("1480");
  await card.getByLabel("Scorecard window").selectOption({ label: "Last 30 days" });
  await expect(page.getByTestId("scorecard-empty")).toHaveText("No turns were recorded in this window.");
  // The baselines do not depend on the window.
  await expect(page.getByTestId("scorecard-retrieval")).toContainText("retrieval_smoke");
});

test("the model monitor lists drift against the pinned baseline, and re-baselining is confirmed and audited by the gateway", async ({
  page,
  request,
}) => {
  await login(page, "Developer mock login");
  await page.getByRole("link", { name: "Model monitor" }).click();
  await expect(page).toHaveURL(/\/health\/model-monitor$/);
  const card = page.getByTestId("model-monitor");
  await expect(card.getByTestId("monitor-verdict")).toHaveText("1 drifted");
  const drift = card.getByRole("row").filter({ hasText: "qwen2.5-7b" });
  await expect(drift).toContainText("p95_latency_ms");
  await expect(drift).toContainText("1800");
  await expect(drift).toContainText("3100");
  await expect(card).toContainText("1 series were skipped");

  await card.getByRole("button", { name: "Re-baseline" }).click();
  await page.getByRole("button", { name: "Cancel" }).click();
  expect((await ops(request)).rebaselines).toEqual([]);

  await card.getByRole("button", { name: "Re-baseline" }).click();
  await page.getByLabel("Type rebaseline").fill("rebaseline");
  await page.getByRole("button", { name: "Confirm" }).click();
  await expect(page.getByRole("dialog")).toHaveCount(0);
  await expect(card.getByTestId("monitor-notice")).toHaveText("Re-baselined 2 series.");
  await expect(card.getByTestId("monitor-verdict")).toHaveText("No drift");
  expect((await ops(request)).rebaselines).toEqual([null]);
});

test("cloud retention is a dry run until the gateway is set to delete, and a real run is confirmed", async ({ page, request }) => {
  await login(page, "SuperAdmin mock login");
  await page.getByRole("link", { name: "Platform", exact: true }).click();
  const card = page.getByTestId("cloud-retention");
  await expect(card.getByTestId("retention-mode")).toHaveText("Dry run only");
  await expect(card).toContainText("only reports what it would delete");
  // No way to run a deleting pass from a gateway that is not set to delete.
  await expect(card.getByRole("button", { name: "Run as configured" })).toHaveCount(0);

  await card.getByRole("button", { name: "Dry run" }).click();
  await expect(card.getByTestId("retention-summary")).toContainText("dry run");
  await expect(card.getByTestId("retention-summary")).toContainText("3 candidates, 0 deleted");
  expect((await ops(request)).retention_runs).toMatchObject([{ mode: "dry_run", deleted: 0 }]);

  await request.post(`${gateway}/__test/ops-config`, { data: { retention_deletes: true } });
  await page.reload();
  await expect(card.getByTestId("retention-mode")).toHaveText("Deleting");
  await card.getByRole("button", { name: "Run as configured" }).click();
  await page.getByLabel("Type purge").fill("purge");
  await page.getByRole("button", { name: "Confirm" }).click();
  await expect(page.getByRole("dialog")).toHaveCount(0);
  await expect(card.getByTestId("retention-summary")).toContainText("3 candidates, 3 deleted");
  expect((await ops(request)).retention_runs.at(-1)).toMatchObject({ mode: "enforce", deleted: 3 });
});

test("an Admin sees the scorecard and monitor but never asks for cloud retention", async ({ page }) => {
  await login(page, "Developer mock login");
  await page.goto("/platform");
  await expect(page.getByTestId("settings-super-only")).toBeVisible();
  await expect(page.getByRole("link", { name: "Platform", exact: true })).toHaveCount(0);
  await expect(page.getByTestId("cloud-retention")).toHaveCount(0);
});
