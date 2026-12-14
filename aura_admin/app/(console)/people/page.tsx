"use client";

import { AccessPanel } from "@/components/people/access-panel";
import { UsersDirectory } from "@/components/people/users-directory";
import { PageHeader } from "@/components/ui/page-header";
import { useI18n } from "@/lib/i18n/context";

/**
 * People and billing > People (2026-12-13): the people directory and one person's page (role,
 * token limit, each workspace's plan, discount and payments; Super Admin) above the operators and
 * their roles (Admin). Before, these were the Users and Access pages, and roles could be changed
 * on both; now both ways of changing a role sit on one page.
 */
export default function PeoplePage() {
  const { t } = useI18n();
  return (
    <>
      <PageHeader title={t("nav.people")}>{t("people.sub")}</PageHeader>
      <UsersDirectory />
      <section aria-labelledby="people-access" className="mt-8 border-t border-line pt-6">
        <h2 id="people-access" className="mb-2 text-[15px] font-semibold">
          {t("people.accessHeading")}
        </h2>
        <AccessPanel />
      </section>
    </>
  );
}
