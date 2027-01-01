// Where each console page went when the sidebar shrank to seven sections (2026-12-13, branch
// claude/simpler-admin-web-layout; docs/plans/simpler-admin-web-layout_plan.md). next.config.ts
// turns this list into redirects, so every old address keeps working.
//
// permanent (308): the page moved as it was, one to one, so browsers may remember the move.
// temporary (307): the old page was merged into another or is now a section's front door, so the
// address may come back or point elsewhere later.
//
// Plain data with no imports: next.config.ts loads it at build time.

export type MovedPage = { from: string; to: string; permanent: boolean };

export const MOVED_PAGES: readonly MovedPage[] = [
  // Health
  { from: "/engineer", to: "/health/engineer", permanent: true },
  { from: "/settings/monitoring", to: "/health/monitoring", permanent: true },
  { from: "/health", to: "/", permanent: false },
  // AI stack
  { from: "/ai", to: "/ai/providers", permanent: false },
  { from: "/providers", to: "/ai/providers", permanent: true },
  { from: "/models", to: "/ai/models", permanent: true },
  { from: "/prompts", to: "/ai/prompts", permanent: true },
  { from: "/learning", to: "/ai/learning", permanent: true },
  // Companies (2027-01-01): one list in place of Project Factory's Companies and Members tabs. Not
  // permanent: an email list now opens from its own system's row.
  { from: "/adaptation/companies", to: "/companies", permanent: false },
  { from: "/adaptation/members", to: "/companies", permanent: false },
  // People and billing
  { from: "/users", to: "/people", permanent: true },
  { from: "/access", to: "/people", permanent: false },
  { from: "/customers", to: "/people/workspaces", permanent: true },
  { from: "/customers/held", to: "/people/held", permanent: true },
  { from: "/customers/payments", to: "/people/payments", permanent: true },
  { from: "/pricing", to: "/people/pricing", permanent: true },
  // History
  { from: "/audit", to: "/history", permanent: true },
  { from: "/settings/changes", to: "/history?source=changes", permanent: false },
  // Platform
  { from: "/settings", to: "/platform", permanent: true },
  { from: "/settings/railway", to: "/platform/railway", permanent: true },
  { from: "/settings/space", to: "/platform/space", permanent: true },
  { from: "/settings/cloudflare", to: "/platform/cloudflare", permanent: true },
  { from: "/settings/vector", to: "/platform/vector", permanent: true },
  { from: "/settings/aura", to: "/platform/aura", permanent: true },
  { from: "/settings/keys", to: "/platform/keys", permanent: true },
  { from: "/settings/service-keys", to: "/platform/keys", permanent: false },
];
