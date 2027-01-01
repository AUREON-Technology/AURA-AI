import { Boxes, Building2, HeartPulse, Library, ScrollText, Settings, ShieldCheck, Users, Wrench, type LucideIcon } from "lucide-react";

import type { MessageKey } from "@/lib/i18n";

/** Labels are dictionary keys (src/lib/i18n), translated where they are rendered. */
export type NavTab = {
  href: string;
  label: MessageKey;
  /** Shown only to a Super Admin. The gateway enforces it; hiding it is convenience. */
  superAdminOnly?: boolean;
  /** Active only on its own path, not below it (a section's first tab: "/", "/people", "/platform"). */
  exact?: boolean;
};

/**
 * One sidebar destination (simpler layout plan, 2026-12-13: seven sections). A section with tabs
 * hosts several existing pages under one layout that draws the tabs (src/components/section-tabs.tsx);
 * its href is its first tab's.
 */
export type NavSection = {
  href: string;
  label: MessageKey;
  icon: LucideIcon;
  /** Shown only to a Super Admin. The gateway enforces it; hiding it is convenience. */
  superAdminOnly?: boolean;
  /** The paths this section owns: an exact path, or a prefix when it ends in "/" (and is not "/"). */
  paths: string[];
  tabs?: NavTab[];
  /** Approvals shows how many are pending (src/components/shell.tsx). */
  badge?: "pendingApprovals";
};

/** The one list of console destinations: the sidebar, the tabs, the breadcrumb and the command palette read it. */
export const NAV_SECTIONS: NavSection[] = [
  {
    href: "/",
    label: "nav.health",
    icon: HeartPulse,
    paths: ["/", "/health/"],
    tabs: [
      { href: "/", label: "nav.overview", exact: true },
      { href: "/health/model-monitor", label: "nav.modelMonitor" },
      { href: "/health/engineer", label: "nav.engineerActivity" },
      // Grafana Cloud alert rules and uptime checks: a control-center page (ADR-037).
      { href: "/health/monitoring", label: "settings.tab.monitoring", superAdminOnly: true },
    ],
  },
  {
    href: "/ai/providers",
    label: "nav.aiStack",
    icon: Boxes,
    paths: ["/ai", "/ai/"],
    tabs: [
      { href: "/ai/providers", label: "nav.providers" },
      { href: "/ai/models", label: "nav.models" },
      // What people may pick for their chats, and its price line: GET /admin/model-choices needs Super Admin.
      { href: "/ai/chat-models", label: "nav.chatModels", superAdminOnly: true },
      // The gateway's Cloudflare providers and the Workers AI catalog: control-center calls.
      { href: "/ai/workers-ai", label: "nav.workersAi", superAdminOnly: true },
      { href: "/ai/prompts", label: "nav.prompts" },
      { href: "/ai/tools", label: "nav.tools" },
      // Made files, images and videos (ADR-084): GET /admin/generated-media needs Super Admin.
      { href: "/ai/generated-media", label: "nav.generatedMedia", superAdminOnly: true },
      { href: "/ai/learning", label: "nav.learning" },
    ],
  },
  { href: "/knowledge", label: "nav.knowledge", icon: Library, paths: ["/knowledge", "/knowledge/"] },
  {
    // One company in AURA (ADR-094): a team and the system attached to it. It took Project Factory's
    // place on 2027-01-01. Every route behind it needs Super Admin. The last three tabs work on the
    // connected system chosen in the sidebar.
    href: "/companies",
    label: "nav.companies",
    icon: Building2,
    superAdminOnly: true,
    paths: ["/companies", "/companies/", "/adaptation", "/adaptation/"],
    tabs: [
      { href: "/companies", label: "nav.companies" },
      { href: "/adaptation", label: "nav.factorySources", exact: true },
      { href: "/adaptation/blueprints", label: "nav.factoryBlueprints" },
      { href: "/adaptation/drift", label: "nav.factoryDrift" },
    ],
  },
  {
    href: "/people",
    label: "nav.peopleBilling",
    icon: Users,
    paths: ["/people", "/people/"],
    tabs: [
      // Operators and roles for an Admin; a SuperAdmin also gets the people directory on it.
      { href: "/people", label: "nav.people", exact: true },
      // Audit A10, WP-11, WP-17: every customers, payments and pricing route needs Super Admin.
      // Named Subscriptions since 2027-01-01: a company's people and plan are on Companies.
      { href: "/people/workspaces", label: "nav.workspaces", superAdminOnly: true },
      { href: "/people/held", label: "customers.heldLink", superAdminOnly: true },
      { href: "/people/payments", label: "nav.payments", superAdminOnly: true },
      { href: "/people/pricing", label: "nav.pricing", superAdminOnly: true },
      // 2026-12-20: each plan's daily, hourly and monthly limits.
      { href: "/people/plan-limits", label: "nav.planLimits", superAdminOnly: true },
    ],
  },
  {
    href: "/approvals",
    label: "nav.approvals",
    icon: ShieldCheck,
    paths: ["/approvals", "/approvals/"],
    badge: "pendingApprovals",
  },
  {
    // System care (ADR-093): every /admin/care route needs Super Admin.
    href: "/care",
    label: "nav.care",
    icon: Wrench,
    superAdminOnly: true,
    paths: ["/care", "/care/"],
    tabs: [
      { href: "/care", label: "nav.careRuns", exact: true },
      { href: "/care/faults", label: "nav.careFaults" },
      { href: "/care/map", label: "nav.careMap" },
    ],
  },
  { href: "/history", label: "nav.history", icon: ScrollText, paths: ["/history", "/history/"] },
  {
    href: "/platform",
    label: "nav.platform",
    icon: Settings,
    // The control center (ADR-037): every page behind it needs Super Admin.
    superAdminOnly: true,
    paths: ["/platform", "/platform/"],
    tabs: [
      { href: "/platform", label: "settings.tab.overview", exact: true },
      { href: "/platform/railway", label: "settings.tab.railway" },
      { href: "/platform/space", label: "settings.tab.space" },
      { href: "/platform/cloudflare", label: "settings.tab.cloudflare" },
      { href: "/platform/vector", label: "settings.tab.vector" },
      { href: "/platform/aura", label: "settings.tab.aura" },
      { href: "/platform/keys", label: "settings.tab.keys" },
      // 2026-12-21: the lowest installed app build each platform may use (GET/PUT /admin/client/update-policy).
      { href: "/platform/app-versions", label: "settings.tab.appVersions" },
    ],
  },
];

type Who = { is_super_admin: boolean } | null;

function allowed(entry: { superAdminOnly?: boolean }, me: Who): boolean {
  return !entry.superAdminOnly || Boolean(me?.is_super_admin);
}

/** The sections this operator may open, each with only the tabs they may open. */
export function sectionsFor(me: Who): NavSection[] {
  return NAV_SECTIONS.filter((section) => allowed(section, me)).map((section) => ({
    ...section,
    tabs: section.tabs?.filter((tab) => allowed(tab, me)),
  }));
}

function owns(section: NavSection, pathname: string): boolean {
  return section.paths.some((path) =>
    path !== "/" && path.endsWith("/") ? pathname.startsWith(path) : pathname === path,
  );
}

function tabMatches(tab: NavTab, pathname: string): boolean {
  return tab.exact ? pathname === tab.href : pathname === tab.href || pathname.startsWith(`${tab.href}/`);
}

/** The section a console path belongs to, and its tab when the section has tabs. */
export function sectionFor(pathname: string): { section: NavSection; tab: NavTab | null } | null {
  const section = NAV_SECTIONS.find((entry) => owns(entry, pathname));
  if (!section) {
    return null;
  }
  return { section, tab: section.tabs?.find((tab) => tabMatches(tab, pathname)) ?? null };
}

/** Fired by the top bar's search button; the palette listens for it. */
export const OPEN_PALETTE_EVENT = "aura:open-palette";
