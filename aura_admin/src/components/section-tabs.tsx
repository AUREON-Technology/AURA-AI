"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";

import { useMe } from "@/components/me-context";
import { useI18n } from "@/lib/i18n/context";
import { sectionFor, sectionsFor } from "@/lib/nav";
import { cn } from "@/lib/utils";

/**
 * The tabs of the section the current page belongs to (src/lib/nav.ts), drawn by each section's
 * layout above the page it hosts. Only the tabs this operator may open are shown, and nothing at
 * all when that leaves one tab or none. Each page keeps its own heading under the tabs.
 */
export function SectionTabs({ section: href }: { section: string }) {
  const { t } = useI18n();
  const pathname = usePathname();
  const me = useMe();
  const section = sectionsFor(me).find((entry) => entry.href === href);
  const tabs = section?.tabs ?? [];
  if (!section || tabs.length < 2) {
    return null;
  }
  const active = sectionFor(pathname)?.tab?.href;
  return (
    <nav
      aria-label={t("nav.tabsAria", { section: t(section.label) })}
      className="mb-5 flex gap-1 overflow-x-auto border-b border-line"
    >
      {tabs.map((tab) => (
        <Link
          key={tab.href}
          href={tab.href}
          aria-current={tab.href === active ? "page" : undefined}
          className={cn(
            "-mb-px shrink-0 border-b-2 px-3 py-2 text-[13.5px] font-medium whitespace-nowrap",
            tab.href === active ? "border-brand text-fg" : "border-transparent text-muted hover:text-fg",
          )}
        >
          {t(tab.label)}
        </Link>
      ))}
    </nav>
  );
}

/** A section layout: its tabs, then the page. `section` is the section's href in NAV_SECTIONS. */
export function SectionFrame({ section, children }: { section: string; children: React.ReactNode }) {
  return (
    <>
      <SectionTabs section={section} />
      {children}
    </>
  );
}

