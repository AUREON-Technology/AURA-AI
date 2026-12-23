import { expect, test, type Page, type Route } from "@playwright/test";

// Adaptation upgrade, tier 3: the Project Factory's three tabs. The gateway answers are routed
// here, so the spec checks what the screens do with them, not the mock gateway.

async function signIn(page: Page) {
  await page.goto("/login");
  await page.getByRole("button", { name: "SuperAdmin mock login" }).click();
  await expect(page.getByRole("heading", { name: "Overview", level: 1 })).toBeVisible();
}

const json = (route: Route, body: unknown, status = 200) =>
  route.fulfill({ status, contentType: "application/json", body: JSON.stringify(body) });

// Since the companies plan (2026-12-22) every adaptation call is /admin/blueprint/{company}/...; these
// match any company, so the spec does not depend on which one the switcher starts on.
const api = (path: string) => (url: URL) =>
  new RegExp(`/api/v3/admin/blueprint/[^/]+${path}$`).test(url.pathname);

test("Sources shows the overview, the sources and a running snapshot with its progress", async ({ page }) => {
  let polled = 0;
  const job = {
    id: "job-1", kind: "snapshot", state: "running", requested_by: "sa", created_at: "", updated_at: "",
    finished_at: null, params: {}, progress: { step: "discover", done: 1, total: 2, connector: "hr-db" },
    result: null, error: null, cancel_requested: false,
  };
  await page.route(api("/adaptation/overview"), (route) =>
    json(route, {
      active: { project_id: "p", version: 3, digest: "d", activated_at: "", activated_by: "sa", previous_version: 2 },
      latest_twin: { version: 7, created_at: "", counts: {} },
      drift: { interval_s: 21600, open: 1, paused_tools: 2 },
      jobs: [],
    }),
  );
  await page.route(api("/connectors"), (route) =>
    json(route, {
      connectors: [
        { id: "hr-db", kind: "postgres", display_name: "HR database", endpoint: "", state: "active", identity_mode: "service_account", has_credential: true, registered_at: "", activated_at: "", approval_id: "a1" },
        { id: "docs", kind: "files", display_name: "Handbook", endpoint: "", state: "disabled", identity_mode: "service_account", has_credential: false, registered_at: "", activated_at: null, approval_id: null },
      ],
    }),
  );
  await page.route(api("/approvals"), (route) => json(route, { approvals: [] }));
  await page.route(api("/adaptation/jobs"), (route) => json(route, { job }, 202));
  await page.route(api("/adaptation/jobs/job-1"), (route) => {
    polled += 1;
    return json(route, { job: polled > 1 ? { ...job, state: "succeeded", result: { created: true, version: 8 } } : job });
  });

  await signIn(page);
  await page.goto("/adaptation");
  await expect(page.getByRole("heading", { name: "Sources", level: 1 })).toBeVisible();
  await expect(page.getByText("Version 3")).toBeVisible();
  await expect(page.getByText("Every 6 h")).toBeVisible();
  await expect(page.getByRole("link", { name: "1 change sets" })).toHaveAttribute("href", /\/adaptation\/drift$/);
  await expect(page.getByRole("button", { name: "Turn off HR database" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Ask to turn on again" })).toBeVisible();

  await page.getByRole("button", { name: "Take snapshot now" }).click();
  await expect(page.getByRole("progressbar")).toHaveAttribute("aria-valuenow", "50");
  await expect(page.getByTestId("factory-notice")).toHaveText("Snapshot saved as twin version 8.");
});

test("Blueprints lists hidden columns and offers the next step for a checked version", async ({ page }) => {
  const summary = { version: 4, state: "evaluated", digest: "sha256:x", twin_version: 7, tools: 12, agents: 2, evaluation: { passed: true, mode: "enforce", blocking: [] } };
  await page.route(api("/blueprints"), (route) => json(route, { blueprints: [summary] }));
  await page.route(api("/blueprints/active"), (route) => json(route, { active: null }));
  await page.route(api("/blueprints/4"), (route) =>
    json(route, {
      summary,
      record: { created_by: "sa@example.com", created_at: "2026-12-21T10:00:00Z", dropped: [] },
      data_access: [
        { connector: "hr-db", schema: "public", table: "employees", entity: "e1", shown: ["id", "name"], secret: ["password_hash"], personal: ["email", "salary"], personal_shown: [] },
      ],
    }),
  );
  await page.route(api("/blueprints/4/evaluation"), (route) =>
    json(route, { summary: { passed: true, mode: "enforce", suites: { sensitive_columns: { ok: true, gating: true, ran: 3, passed: 3, total: 3 } } } }),
  );
  await page.route(api("/approvals"), (route) => json(route, { approvals: [] }));

  await signIn(page);
  await page.goto("/adaptation/blueprints");
  const review = page.getByTestId("blueprint-review");
  await expect(review.getByText("Compiled by sa@example.com")).toBeVisible();
  await expect(review.getByText("Hidden: password_hash")).toBeVisible();
  await expect(review.getByText("Hidden: email, salary")).toBeVisible();
  await expect(review.getByRole("checkbox", { name: "employees: email, salary" })).not.toBeChecked();
  await expect(review.getByRole("button", { name: "Compile a new version" })).toBeDisabled();
  await expect(review.getByRole("button", { name: "Ask for approval" })).toBeVisible();
  await expect(review.getByText("sensitive_columns")).toBeVisible();
});

test("the drift inbox shows what changed, the paused tools and the two decisions", async ({ page }) => {
  const summary = { id: "drift_3_8", state: "open", found_at: "2026-12-21T09:00:00Z", from_twin: 7, to_twin: 8, active_version: 3, changes: { removed: 1 }, paused_tools: 1, review_tools: 0, documents: 0, compiled_version: null };
  await page.route(api("/adaptation/drift"), (route) => json(route, { findings: [summary] }));
  await page.route(api("/adaptation/drift/drift_3_8"), (route) =>
    json(route, {
      finding: {
        ...summary,
        change_list: [{ element: "hr-db:attr:employees.dept", kind: "attribute", name: "dept", change: "removed" }],
        affected_tools: [{ tool: "bp3_employees_by_dept", capability: "employees_by_dept", effect: "paused" }],
        document_list: [],
        decided_by: null,
        decided_at: null,
      },
    }),
  );

  await signIn(page);
  await page.goto("/adaptation/drift");
  const finding = page.getByTestId("drift-finding");
  await expect(finding.getByText("1 changes since version 3 went live")).toBeVisible();
  await expect(finding.getByText("attribute removed")).toBeVisible();
  await expect(finding.getByText("employees_by_dept")).toBeVisible();
  await expect(finding.getByRole("button", { name: "Compile a new version" })).toBeVisible();
  await expect(finding.getByRole("button", { name: "Ignore until the next check" })).toBeVisible();
});
