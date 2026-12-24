import { expect, test, type APIRequestContext, type Page } from "@playwright/test";

// Knowledge provenance, source takedown and CAG pins (aura_core/api/admin.py): provenance and
// takedown are Super Admin, pins are Admin. The mock's "handbook", "legacy-feed",
// "stubborn-feed" and "unlicensed-feed" are global sources with provenance, used only here.

const gateway = process.env.AURA_API_URL || "http://127.0.0.1:8010";

type Ops = {
  provenance_writes: Record<string, unknown>[];
  force_alls: Record<string, unknown>[];
  takedowns: { id: string; reason: string; idempotency_key: string | null }[];
  pins: Record<string, boolean>;
  topic_writes: string[][];
  held_articles: { document_id: string; allowed: boolean }[];
};

async function ops(request: APIRequestContext) {
  return (await (await request.get(`${gateway}/__test/ops`)).json()) as Ops;
}

test.beforeEach(async ({ request }) => {
  await request.post(`${gateway}/__test/reset-ops?area=knowledge`);
});

async function openKnowledge(page: Page, login: string) {
  await page.goto("/login");
  await page.getByRole("button", { name: login }).click();
  await expect(page.getByRole("heading", { name: "Overview", level: 1 })).toBeVisible();
  await page.getByRole("link", { name: "Knowledge" }).click();
  await expect(page.getByRole("heading", { name: "Knowledge", level: 1 })).toBeVisible();
}

const row = (page: Page, id: string) => page.getByRole("row").filter({ hasText: id });

test("a takedown asks for the source id and a reason, then shows what was retired", async ({ page, request }) => {
  await openKnowledge(page, "SuperAdmin mock login");
  await expect(row(page, "legacy-feed")).toContainText("approved");

  await row(page, "legacy-feed").getByRole("button", { name: "Take down source legacy-feed" }).click();
  // A wrong word, then no reason: nothing is sent either time.
  await page.getByLabel("Type legacy-feed").fill("legacy");
  await page.getByRole("button", { name: "Confirm" }).click();
  await expect(page.getByText("Type legacy-feed to confirm")).toBeVisible();
  await page.getByLabel("Type legacy-feed").fill("legacy-feed");
  await page.getByLabel("Why is it being taken down?").fill("no");
  await page.getByRole("button", { name: "Confirm" }).click();
  await expect(page.getByText("Give a reason of at least 3 characters.")).toBeVisible();
  expect((await ops(request)).takedowns).toEqual([]);

  await page.getByLabel("Why is it being taken down?").fill("Licence withdrawn by the publisher");
  await page.getByRole("button", { name: "Confirm" }).click();
  await expect(page.getByRole("dialog")).toHaveCount(0);

  await expect(page.getByTestId("knowledge-notice")).toHaveText("Took down legacy-feed: 4 documents retired, 12 chunks removed.");
  await expect(row(page, "legacy-feed")).toContainText("restricted");
  await expect(row(page, "legacy-feed").getByRole("cell", { name: "no", exact: true })).toBeVisible();
  const [taken] = (await ops(request)).takedowns;
  expect(taken).toMatchObject({ id: "legacy-feed", reason: "Licence withdrawn by the publisher" });
  // Confirmed writes carry an idempotency key (audit A2): a takedown is keyed on the gateway.
  expect(taken.idempotency_key).toBeTruthy();
});

test("a takedown that retired only some documents says so and can be run again", async ({ page }) => {
  await openKnowledge(page, "SuperAdmin mock login");
  await row(page, "stubborn-feed").getByRole("button", { name: "Take down source stubborn-feed" }).click();
  await page.getByLabel("Type stubborn-feed").fill("stubborn-feed");
  await page.getByLabel("Why is it being taken down?").fill("Takedown request received");
  await page.getByRole("button", { name: "Confirm" }).click();
  await expect(page.getByTestId("knowledge-notice")).toContainText("only 3 of 5 documents were retired (2 failed)");
  // Still offered: the gateway says a takedown is safe to run again.
  await expect(row(page, "stubborn-feed").getByRole("button", { name: "Take down source stubborn-feed" })).toBeVisible();
});

test("provenance sends only what changed, and a licence off the allow-list is refused", async ({ page, request }) => {
  await openKnowledge(page, "SuperAdmin mock login");
  await expect(row(page, "handbook")).toContainText("CC-BY-4.0");

  await row(page, "handbook").getByRole("button", { name: "Edit the provenance of handbook" }).click();
  const dialog = page.getByRole("dialog");
  await page.getByLabel("Type save").fill("save");
  await dialog.getByRole("button", { name: "Confirm" }).click();
  await expect(dialog.getByText("Nothing was changed.")).toBeVisible();

  await dialog.getByLabel("Licence (SPDX id)").fill("GPL-3.0");
  await dialog.getByRole("button", { name: "Confirm" }).click();
  await expect(dialog.getByText("this licence is not accepted for the global corpus")).toBeVisible();

  await dialog.getByLabel("Licence (SPDX id)").fill("MIT");
  await dialog.getByLabel("Publisher").fill("Example Docs Team");
  await dialog.getByRole("button", { name: "Confirm" }).click();
  await expect(page.getByRole("dialog")).toHaveCount(0);
  await expect(row(page, "handbook")).toContainText("MIT");
  const writes = (await ops(request)).provenance_writes;
  // The refused attempt reached the gateway; the accepted one carries only the two edited fields.
  expect(writes[writes.length - 1]).toEqual({ publisher: "Example Docs Team", license_spdx: "MIT" });
  expect(writes[writes.length - 2]).toEqual({ license_spdx: "GPL-3.0" });
});

test("a Super Admin can force a licence off the allow-list, with a reason that is shown", async ({ page, request }) => {
  await openKnowledge(page, "SuperAdmin mock login");
  await row(page, "handbook").getByRole("button", { name: "Edit the provenance of handbook" }).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByLabel("Licence (SPDX id)").fill("GPL-3.0");
  await dialog.getByTestId("force-licence").check();
  await page.getByLabel("Type save").fill("save");
  await dialog.getByRole("button", { name: "Confirm" }).click();
  // No reason: the gateway refuses and nothing changes.
  await expect(dialog.getByText("a forced add needs force_reason", { exact: false })).toBeVisible();

  await dialog.getByLabel("Why (kept on the source and in the audit log)").fill("Signed licence from the publisher");
  await dialog.getByRole("button", { name: "Confirm" }).click();
  await expect(page.getByRole("dialog")).toHaveCount(0);
  await expect(row(page, "handbook")).toContainText("forced");
  await expect(row(page, "handbook").getByTestId("licence-override")).toContainText("Signed licence from the publisher");
  const writes = (await ops(request)).provenance_writes;
  expect(writes[writes.length - 1]).toEqual({
    license_spdx: "GPL-3.0", force: true, force_reason: "Signed licence from the publisher",
  });
});

test("Force all forces every source the licence checks keep out, with one reason", async ({ page, request }) => {
  await openKnowledge(page, "SuperAdmin mock login");
  await expect(row(page, "unlicensed-feed")).toContainText("not ingested");
  await page.getByRole("button", { name: "Force every source the licence checks keep out" }).click();
  const dialog = page.getByRole("dialog");
  await expect(dialog).toContainText("1 sources are kept out by the licence checks");
  await page.getByLabel("Type force all").fill("force all");
  await dialog.getByRole("button", { name: "Confirm" }).click();
  // No reason: refused in the console, nothing reaches the gateway.
  await expect(dialog.getByText("Give a reason of 3 to 500 characters.")).toBeVisible();
  expect((await ops(request)).force_alls).toEqual([]);

  await dialog.getByLabel("Why are they all being forced?").fill("Owner's call: ingest every registered source");
  await dialog.getByRole("button", { name: "Confirm" }).click();
  await expect(page.getByRole("dialog")).toHaveCount(0);
  await expect(page.getByTestId("knowledge-notice")).toContainText("Forced 1, approved 0");
  await expect(row(page, "unlicensed-feed")).toContainText("forced");
  await expect(row(page, "unlicensed-feed").getByTestId("licence-override")).toContainText("Owner's call");
  expect((await ops(request)).force_alls).toEqual([{ force_reason: "Owner's call: ingest every registered source" }]);
});

test("an Admin does not see Force all", async ({ page }) => {
  await openKnowledge(page, "Developer mock login");
  await expect(row(page, "unlicensed-feed")).toBeVisible();
  await expect(page.getByRole("button", { name: "Force every source the licence checks keep out" })).toHaveCount(0);
});

test("marking a source restricted is its own explicit choice", async ({ page, request }) => {
  await openKnowledge(page, "SuperAdmin mock login");
  await row(page, "handbook").getByRole("button", { name: "Edit the provenance of handbook" }).click();
  await page.getByLabel("Restricted: never ingested, whatever licence it states").check();
  await page.getByLabel("Type save").fill("save");
  await page.getByRole("dialog").getByRole("button", { name: "Confirm" }).click();
  await expect(page.getByRole("dialog")).toHaveCount(0);
  await expect(row(page, "handbook")).toContainText("restricted");
  expect((await ops(request)).provenance_writes).toEqual([{ restricted: true }]);

  // Reopened, the box reflects the saved state; saving it unchanged is "nothing changed", never a lift.
  await row(page, "handbook").getByRole("button", { name: "Edit the provenance of handbook" }).click();
  await expect(page.getByLabel("Restricted: never ingested, whatever licence it states")).toBeChecked();
  await page.getByLabel("Type save").fill("save");
  await page.getByRole("dialog").getByRole("button", { name: "Confirm" }).click();
  await expect(page.getByText("Nothing was changed.")).toBeVisible();
});

test("an Admin can pin and unpin handbook documents but sees no takedown or provenance", async ({ page, request }) => {
  await openKnowledge(page, "Developer mock login");
  await expect(row(page, "legacy-feed")).toBeVisible();
  await expect(page.getByRole("button", { name: /Take down source/ })).toHaveCount(0);
  await expect(page.getByRole("button", { name: /Edit the provenance/ })).toHaveCount(0);

  const card = page.getByTestId("cag-pins");
  await card.getByLabel("Source").selectOption("handbook");
  await card.getByRole("button", { name: "Show documents" }).click();
  await expect(card.getByText("Introduction")).toBeVisible();
  await expect(card.getByText("Draft notes")).toBeVisible();

  await card.getByRole("button", { name: "Pin document handbook:intro", exact: true }).click();
  await page.getByLabel("Type pin").fill("pin");
  await page.getByRole("button", { name: "Confirm" }).click();
  await expect(page.getByRole("dialog")).toHaveCount(0);
  await expect(card.getByRole("row").filter({ hasText: "Introduction" })).toContainText("pinned");
  expect((await ops(request)).pins).toEqual({ "handbook:intro": true });

  await card.getByRole("button", { name: "Unpin document handbook:intro" }).click();
  await page.getByLabel("Type unpin").fill("unpin");
  await page.getByRole("button", { name: "Confirm" }).click();
  await expect(page.getByRole("dialog")).toHaveCount(0);
  await expect(card.getByRole("row").filter({ hasText: "Introduction" })).toContainText("not pinned");
  expect((await ops(request)).pins).toEqual({ "handbook:intro": false });

  // The gateway refuses a document under VERIFIED trust; its words reach the dialog.
  await card.getByRole("button", { name: "Pin document handbook:draft", exact: true }).click();
  await page.getByLabel("Type pin").fill("pin");
  await page.getByRole("button", { name: "Confirm" }).click();
  await expect(page.getByText("global CAG pins require VERIFIED or INTERNAL trust")).toBeVisible();
});

test("a Wikipedia source shows the topics it reads and a Super Admin changes them", async ({ page, request }) => {
  await openKnowledge(page, "SuperAdmin mock login");
  const wiki = row(page, "arabic-wiki").first();
  await expect(wiki.getByTestId("source-topics")).toContainText("العلوم · التاريخ");
  await expect(row(page, "handbook").getByTestId("source-topics")).toHaveCount(0);

  await wiki.getByRole("button", { name: "Edit the topics of arabic-wiki" }).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByLabel(/One topic per line/).fill("الفيزياء\n\n الأدب العربي ");
  await page.getByLabel("Type save").fill("save");
  await dialog.getByRole("button", { name: "Confirm" }).click();
  await expect(page.getByRole("dialog")).toHaveCount(0);
  await expect(wiki.getByTestId("source-topics")).toContainText("الفيزياء · الأدب العربي");
  expect((await ops(request)).topic_writes).toEqual([["الفيزياء", "الأدب العربي"]]);
});

test("a Super Admin allows a held article, holds it again, and removes it only after confirming", async ({ page, request }) => {
  await openKnowledge(page, "SuperAdmin mock login");
  const card = page.getByTestId("held-back");
  const article = card.getByRole("row").filter({ has: page.getByRole("cell", { name: "Adult article", exact: true }) });
  await expect(article).toContainText("hidden from every search");
  // The refresh never stored this one, so there is nothing to remove.
  await expect(card.getByRole("row").filter({ hasText: "Another adult article" })).toContainText("not stored");
  await expect(card.getByRole("button", { name: "Remove Another adult article" })).toHaveCount(0);

  await card.getByRole("button", { name: "Allow Adult article", exact: true }).click();
  await expect(article).toContainText("allowed");
  await card.getByRole("button", { name: "Hold back Adult article again", exact: true }).click();
  await expect(article).toContainText("hidden from every search");

  await card.getByRole("button", { name: "Remove Adult article", exact: true }).click();
  await page.getByRole("button", { name: "Confirm" }).click();
  await expect(page.getByText("Type remove to confirm")).toBeVisible();
  expect((await ops(request)).held_articles).toHaveLength(2);
  await page.getByLabel("Type remove").fill("remove");
  await page.getByRole("button", { name: "Confirm" }).click();
  await expect(page.getByRole("dialog")).toHaveCount(0);
  await expect(card.getByRole("cell", { name: "Adult article", exact: true })).toHaveCount(0);
  expect((await ops(request)).held_articles).toHaveLength(1);
});

test("an Admin sees the held articles but cannot decide on them", async ({ page }) => {
  await openKnowledge(page, "Developer mock login");
  const card = page.getByTestId("held-back");
  await expect(card.getByText("Another adult article")).toBeVisible();
  await expect(card.getByRole("button")).toHaveCount(0);
  await expect(page.getByRole("button", { name: /Edit the topics/ })).toHaveCount(0);
});
