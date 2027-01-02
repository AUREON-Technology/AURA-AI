"use client";

import { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";

import type { Company } from "@/lib/adaptation";
import { api } from "@/lib/api";

/** Where the chosen company is remembered between visits (this browser only). */
export const COMPANY_STORAGE_KEY = "aura.console.company";

export type CompanyScope = {
  /** Every company the gateway lists, or null until the first answer. */
  companies: Company[] | null;
  /** The slug every Sources, Blueprints and Drift call is made for, or null while nothing is chosen. */
  company: string | null;
  /** A refusal or outage when listing the companies. */
  error: unknown;
  choose: (slug: string) => void;
  /** Read the list again, e.g. after a company was created or disabled. */
  reload: () => Promise<void>;
};

const NONE: CompanyScope = {
  companies: null,
  company: null,
  error: null,
  choose: () => undefined,
  reload: async () => undefined,
};

const CompanyContext = createContext<CompanyScope>(NONE);

/** The company chosen in the shell, and the list it was chosen from (see `CompanyProvider`). */
export function useCompanies(): CompanyScope {
  return useContext(CompanyContext);
}

/**
 * The connected system a Sources, Blueprints or Drift page works on. Those pages render only once the layout has
 * resolved a company (`CompanyGate`), so the slug is always there; a page outside that gate gets
 * an empty string, which no route accepts, rather than a call to the wrong company.
 */
export function useCompany(): string {
  return useContext(CompanyContext).company ?? "";
}

/** The chosen system's name, for the headings of the pages that work on it. */
export function useCompanyName(): string {
  const { companies, company } = useContext(CompanyContext);
  return companies?.find((c) => c.slug === company)?.name ?? company ?? "";
}

function remembered(): string | null {
  try {
    return window.localStorage.getItem(COMPANY_STORAGE_KEY);
  } catch {
    return null;
  }
}

/** The remembered company if it still exists and is on; else the first one that is on; else the first. */
export function pickCompany(companies: Company[], saved: string | null): string | null {
  const on = (c: Company) => c.state !== "disabled";
  return (
    companies.find((c) => c.slug === saved && on(c))?.slug ??
    companies.find(on)?.slug ??
    companies[0]?.slug ??
    null
  );
}

/**
 * Holds the company switcher's state for the whole console (companies plan, 2026-12-22). Only a
 * Super Admin may list companies, so anyone else gets an empty scope and no call is made.
 */
export function CompanyProvider({ enabled, children }: { enabled: boolean; children: React.ReactNode }) {
  const [companies, setCompanies] = useState<Company[] | null>(null);
  const [chosen, setChosen] = useState<string | null>(null);
  const [error, setError] = useState<unknown>(null);

  const reload = useCallback(async () => {
    if (!enabled) return;
    try {
      const body = await api<{ companies: Company[] }>("/admin/companies");
      setCompanies(body.companies);
      setError(null);
    } catch (err) {
      setError(err);
      setCompanies((current) => current ?? []);
    }
  }, [enabled]);

  useEffect(() => {
    // The saved choice is read after hydration, so the first paint matches the server's.
    setChosen(remembered());
    void reload();
  }, [reload]);

  const choose = useCallback((slug: string) => {
    setChosen(slug);
    try {
      window.localStorage.setItem(COMPANY_STORAGE_KEY, slug);
    } catch {
      // A browser that refuses storage still switches; it just forgets on the next visit.
    }
  }, []);

  const value = useMemo<CompanyScope>(
    () => ({
      companies,
      company: companies ? pickCompany(companies, chosen) : null,
      error,
      choose,
      reload,
    }),
    [companies, chosen, error, choose, reload],
  );

  return <CompanyContext.Provider value={value}>{children}</CompanyContext.Provider>;
}
