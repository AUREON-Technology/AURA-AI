"use client";

import Link from "next/link";
import { Fragment } from "react";

import { useCompanies } from "@/components/company-context";
import { Alert } from "@/components/ui/alert";
import { Select } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { useI18n } from "@/lib/i18n/context";
import type { MessageKey } from "@/lib/i18n";

/** The page that lists companies and connected systems, and where the first system is made. */
export const COMPANIES_PATH = "/companies";

/**
 * The connected-system switcher in the shell's sidebar (Super Admin only; the shell decides). The choice
 * is the `<company>` in every Sources, Blueprints and Drift call (`/admin/blueprint/{company}/...`).
 */
export function CompanySwitcher() {
  const { t } = useI18n();
  const { companies, company, choose } = useCompanies();
  // One fixed-height slot for all three states: the sidebar's sliding highlight is measured once, so
  // a switcher that changed height when the list arrived would leave it pointing at the wrong link.
  return (
    <div className="mx-2 mb-3 h-14 max-desk:w-full desk:mb-4">
      {!companies ? (
        <Skeleton className="h-full" />
      ) : companies.length === 0 ? (
        <Link
          href={COMPANIES_PATH}
          className="flex h-full items-center rounded-sm border border-dashed border-line-strong px-3 text-[13px] text-accent underline-offset-4 hover:underline"
        >
          {t("company.switcher.none")}
        </Link>
      ) : (
        <label className="flex h-full flex-col justify-center gap-1 text-[11.5px] font-medium text-muted">
          {t("company.switcher.label")}
          <Select
            value={company ?? ""}
            onChange={(event) => choose(event.target.value)}
            data-testid="company-switcher"
            className="h-8 text-[13px] text-fg"
          >
            {companies.map((c) => (
              <option key={c.slug} value={c.slug}>
                {c.state === "active" ? c.name : `${c.name} · ${t(`company.state.${c.state}` as MessageKey)}`}
              </option>
            ))}
          </Select>
        </label>
      )}
    </div>
  );
}

/**
 * Renders a Sources, Blueprints or Drift page only once a system is chosen, and again from scratch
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
  return <Fragment key={company}>{children}</Fragment>;
}
