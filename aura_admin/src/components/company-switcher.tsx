"use client";

import Link from "next/link";
import { Fragment } from "react";

import { useCompanies } from "@/components/company-context";
import { Alert } from "@/components/ui/alert";
import { Select } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { useI18n } from "@/lib/i18n/context";
import type { Company } from "@/lib/adaptation";
import type { MessageKey } from "@/lib/i18n";

/** The page that lists companies and connected systems, and where the first system is made. */
export const COMPANIES_PATH = "/companies";

/**
 * The connected-system picker above every Sources, Blueprints and Drift page (`CompanyGate`). The choice
 * is the `<company>` in every call they make (`/admin/blueprint/{company}/...`). Until 2027-01-02 it was
 * in the sidebar, which a phone scrolls away, so a page could show one system's rows under no name.
 */
function CompanySwitcher({ companies, company }: { companies: Company[]; company: string }) {
  const { t } = useI18n();
  const { choose } = useCompanies();
  return (
    <label className="mb-5 flex max-w-xs flex-col gap-1 text-[12.5px] font-medium text-muted">
      {t("company.switcher.label")}
      <Select
        value={company}
        onChange={(event) => choose(event.target.value)}
        data-testid="company-switcher"
        className="text-[13.5px] text-fg"
      >
        {companies.map((c) => (
          <option key={c.slug} value={c.slug}>
            {c.state === "active" ? c.name : `${c.name} · ${t(`company.state.${c.state}` as MessageKey)}`}
          </option>
        ))}
      </Select>
    </label>
  );
}

/**
 * Names the chosen system, then renders a Sources, Blueprints or Drift page for it, again from scratch
 * whenever the choice changes, so no page keeps one system's rows while showing another's name.
 */
export function CompanyGate({ children }: { children: React.ReactNode }) {
  const { t, errorText } = useI18n();
  const { companies, company, error } = useCompanies();
  if (!companies) {
    return <Skeleton className="h-40 w-full" />;
  }
  if (!company) {
    return (
      <div data-testid="no-company">
        {error ? <Alert>{errorText(error)}</Alert> : null}
        <p className="text-[13.5px] text-muted">
          {t("company.none.body")}{" "}
          <Link href={COMPANIES_PATH} className="text-accent underline-offset-4 hover:underline">
            {t("company.none.link")}
          </Link>
        </p>
      </div>
    );
  }
  return (
    <>
      <CompanySwitcher companies={companies} company={company} />
      <Fragment key={company}>{children}</Fragment>
    </>
  );
}
