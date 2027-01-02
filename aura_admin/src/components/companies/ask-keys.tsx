"use client";

import { useCallback, useEffect, useState } from "react";

import { ConfirmDialog } from "@/components/confirm-dialog";
import { TokenPanel } from "@/components/platform/service-keys-panel";
import { Alert } from "@/components/ui/alert";
import { Card, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { api } from "@/lib/api";
import { formatDay, formatMoment } from "@/lib/dates";
import { useI18n } from "@/lib/i18n/context";
import type { CompanyAskUse, IssuedServiceKey } from "@/lib/types";

/** Requests a minute one key may make: the company's server asks for all its staff with it. */
const RATE = 10;

/** ADR-097: today's questions from a company's own apps, and the keys its server asks with. */
export function AskKeys({ slug, name }: { slug: string; name: string }) {
  const { t, errorText, lang } = useI18n();
  const [use, setUse] = useState<CompanyAskUse | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [issued, setIssued] = useState<IssuedServiceKey | null>(null);
  const path = `/api/v3/blueprint/${slug}/ask`;

  const load = useCallback(async () => {
    try {
      setUse(await api<CompanyAskUse>(`/admin/companies/${encodeURIComponent(slug)}/ask`));
      setError(null);
    } catch (err) {
      setError(err);
    }
  }, [slug]);

  useEffect(() => {
    void load();
  }, [load]);

  // A refusal is thrown to the confirm dialog, which shows it.
  async function make() {
    const made = await api<IssuedServiceKey>("/admin/service-keys", {
      method: "POST",
      // A key's name takes no "_", which a system's address may have.
      body: JSON.stringify({ name: `${slug.replaceAll("_", "-")}-apps`, routes: [`POST ${path}`], rate_per_minute: RATE }),
    });
    setIssued(made);
    await load();
  }

  return (
    <section className="mb-7 flex flex-col gap-4">
      {issued ? (
        <TokenPanel issued={issued} onDismiss={() => setIssued(null)} body={t("askKeys.tokenBody", { name })} />
      ) : null}
      <Card data-testid="ask-keys">
        <CardTitle>{t("askKeys.title")}</CardTitle>
        <p className="mt-1 max-w-[70ch] text-[13px] text-muted">{t("askKeys.body", { name })}</p>
        {error ? <Alert className="mt-3 mb-0">{errorText(error)}</Alert> : null}
        {!use && !error ? <Skeleton className="mt-3 h-24 w-full" /> : null}
        {use ? (
          <>
            <dl className="mt-3 grid grid-cols-[auto_1fr] gap-x-5 gap-y-2 text-[13.5px]">
              <dt className="text-muted">{t("askKeys.today")}</dt>
              <dd className="min-w-0 break-words">
                {t("askKeys.todayOf", { used: use.used, allowed: use.allowed, each: use.per_person })}
              </dd>
              <dt className="text-muted">{t("askKeys.resets")}</dt>
              <dd className="min-w-0 break-words">{formatMoment(use.resets_at, lang)}</dd>
              <dt className="text-muted">{t("askKeys.address")}</dt>
              <dd className="min-w-0">
                <code dir="ltr" className="text-[12.5px] break-all">{path}</code>
              </dd>
            </dl>
            {use.keys.length === 0 ? (
              <p className="mt-4 text-[13.5px] text-muted">{t("askKeys.none", { name })}</p>
            ) : (
              <ul className="mt-4 flex flex-col gap-3">
                {use.keys.map((key) => (
                  <li key={key.key_id} className="flex flex-wrap items-center justify-between gap-2 border-t border-line pt-3">
                    <div className="min-w-0 text-[13.5px]">
                      <span dir="ltr" className="font-semibold">{key.name}</span>
                      <div className="text-[12.5px] break-words text-muted">
                        {t("askKeys.made", { date: formatDay(key.created_at, lang), by: key.created_by })}
                      </div>
                    </div>
                    <ConfirmDialog
                      danger
                      label={t("askKeys.stopFor", { name: key.name })}
                      title={t("askKeys.stopTitle", { name: key.name })}
                      confirmText={t("askKeys.stopWord")}
                      body={<p className="text-[13px]">{t("askKeys.stopBody", { company: name })}</p>}
                      onConfirm={async () => {
                        await api(`/admin/service-keys/${encodeURIComponent(key.key_id)}/revoke`, { method: "POST" });
                        await load();
                      }}
                    >
                      {t("askKeys.stop")}
                    </ConfirmDialog>
                  </li>
                ))}
              </ul>
            )}
            <div className="mt-5">
              <ConfirmDialog
                title={t("askKeys.makeTitle", { name })}
                confirmText={t("askKeys.makeWord")}
                body={<p className="text-[13px] text-muted">{t("askKeys.makeBody", { name })}</p>}
                onConfirm={make}
              >
                {t("askKeys.make")}
              </ConfirmDialog>
            </div>
          </>
        ) : null}
      </Card>
    </section>
  );
}
