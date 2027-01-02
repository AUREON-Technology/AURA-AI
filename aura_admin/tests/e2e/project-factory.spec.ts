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
  // The gateway refuses to check a version twice once it passed, so that is not offered.
  await expect(review.getByRole("button", { name: /^Run checks/ })).toHaveCount(0);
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

test("a first version goes from the snapshot to live, and its checks are found again after leaving", async ({ page }) => {
  // One small gateway: the version's state moves as the real one moves it (adaptation/deployment.py).
  const made = { version: 1, state: "proposed", digest: "sha256:first", twin_version: 1, tools: 261, agents: 3, evaluation: null as unknown };
  const checked = { passed: true, mode: "enforce", blocking: [] };
  const active = { project_id: "velvet", version: 1, digest: "sha256:first", activated_at: "", activated_by: "sa", previous_version: null };
  let exists = false;
  let live = false;
  let granted = false;
  let job: Record<string, unknown> | null = null;
  const compiled: unknown[] = [];
  const finish = () => {
    job = { ...job, state: "succeeded", result: { evaluation: checked } };
    Object.assign(made, { state: "evaluated", evaluation: checked });
  };
  await page.route(api("/adaptation/overview"), (route) =>
    json(route, {
      active: live ? active : null,
      latest_twin: { version: 1, created_at: "2027-01-02T01:47:20Z", counts: {} },
      drift: { interval_s: 0, open: 0, paused_tools: 0 },
      jobs: job ? [job] : [],
    }),
  );
  await page.route(api("/blueprints"), (route) => json(route, { blueprints: exists ? [made] : [] }));
  await page.route(api("/blueprints/active"), (route) => json(route, { active: live ? active : null }));
  await page.route(api("/twin/versions/1/compile"), (route) => {
    compiled.push(route.request().postDataJSON());
    exists = true;
    return json(route, { summary: made }, 201);
  });
  await page.route(api("/blueprints/1"), (route) =>
    json(route, { summary: made, record: { created_by: "sa", created_at: "2027-01-02T02:00:00Z", dropped: [] }, data_access: [] }),
  );
  await page.route(api("/blueprints/1/evaluation"), (route) =>
    made.evaluation ? json(route, { summary: { ...checked, suites: {} } }) : json(route, { error: "not_found", message: "none" }, 404),
  );
  await page.route(api("/approvals"), (route) =>
    json(route, { approvals: granted ? [{ id: "apr-1", kind: "blueprint_deployment", summary: "", status: "approved", artefact_digest: made.digest }] : [] }),
  );
  await page.route(api("/adaptation/jobs"), (route) => {
    job = { id: "job-9", kind: "evaluate", state: "running", requested_by: "sa", created_at: "", updated_at: "", finished_at: null,
      params: { version: 1 }, progress: { step: "evaluate", done: 96, total: 261 }, result: null, error: null, cancel_requested: false };
    return json(route, { job }, 202);
  });
  await page.route(api("/adaptation/jobs/job-9"), (route) => json(route, { job }));
  await page.route(api("/blueprints/1/request-approval"), (route) => json(route, { approval: { id: "apr-1" } }, 201));
  await page.route(api("/blueprints/1/approve"), (route) => {
    made.state = "approved";
    return json(route, { summary: made });
  });
  await page.route(api("/blueprints/1/deploy"), (route) => {
    made.state = "active";
    live = true;
    return json(route, { active });
  });

  await signIn(page);
  await page.goto("/adaptation");
  await expect(page.getByTestId("first-tools-next")).toContainText("Snapshot 1 is saved.");
  await page.getByRole("link", { name: "Build the first tools" }).click();

  const steps = page.getByTestId("first-tools");
  const now = steps.locator('[aria-current="step"]');
  await expect(steps).toContainText("Snapshot 1, 2027-01-02");
  await expect(now).toContainText("Build the tools");
  await now.getByRole("button", { name: "Build the tools" }).click();
  await expect(page.getByTestId("factory-notice")).toContainText("Version 1 is built, with 261 tools.");
  expect(compiled).toEqual([{}]); // no personal column is allowed from here

  await expect(now).toContainText("Check them");
  await now.getByRole("button", { name: "Run the checks" }).click();
  await expect(now.getByRole("progressbar")).toHaveAttribute("aria-valuenow", "37");
  await page.goto("/adaptation/drift");
  await expect(page.getByTestId("drift-empty")).toHaveText("There is no live blueprint to compare with yet.");
  await page.goto("/adaptation/blueprints");
  await expect(now.getByRole("progressbar")).toHaveAttribute("aria-valuenow", "37");

  finish();
  await expect(now).toContainText("Approve them");
  const review = page.getByTestId("blueprint-review");
  await review.getByRole("button", { name: "Ask for approval" }).click();
  await expect(review.getByText("An approval request is open.")).toBeVisible();
  granted = true;
  await page.reload();
  await review.getByRole("button", { name: "Approve", exact: true }).click();
  await page.getByLabel("Type approve").fill("approve");
  await page.getByRole("button", { name: "Confirm" }).click();

  await expect(now).toContainText("Go live");
  await review.getByRole("button", { name: "Deploy" }).click();
  await expect(page.getByRole("dialog")).toContainText("Make version 1 live? The people who may use VELVET get its tools from then on.");
  await page.getByLabel("Type deploy").fill("deploy");
  await page.getByRole("button", { name: "Confirm" }).click();
  await expect(page.getByTestId("factory-notice")).toContainText("Version 1 is live.");
  await expect(steps).toHaveCount(0);
});

test("checks that stopped before the end say so and can be run again", async ({ page }) => {
  const summary = { version: 1, state: "proposed", digest: "d", twin_version: 1, tools: 5, agents: 1, evaluation: null };
  await page.route(api("/adaptation/overview"), (route) =>
    json(route, {
      active: null,
      latest_twin: { version: 1, created_at: "2027-01-02T01:47:20Z", counts: {} },
      drift: { interval_s: 0, open: 0, paused_tools: 0 },
      jobs: [{ id: "job-3", kind: "evaluate", state: "interrupted", requested_by: "sa", created_at: "", updated_at: "", finished_at: "", params: { version: 1 }, progress: {}, result: null, error: null, cancel_requested: false }],
    }),
  );
  await page.route(api("/blueprints"), (route) => json(route, { blueprints: [summary] }));
  await page.route(api("/blueprints/1"), (route) =>
    json(route, { summary, record: { created_by: "sa", created_at: "2027-01-02T02:00:00Z", dropped: [] }, data_access: [] }),
  );
  await signIn(page);
  await page.goto("/adaptation/blueprints");
  const now = page.getByTestId("first-tools").locator('[aria-current="step"]');
  await expect(now).toContainText("The last checks stopped before the end");
  await expect(now.getByRole("button", { name: "Run the checks" })).toBeEnabled();
});
