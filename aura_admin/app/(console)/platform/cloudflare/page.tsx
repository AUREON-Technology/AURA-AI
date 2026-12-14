"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";

import { R2Panel } from "@/components/cloudflare/r2-panel";
import { UsagePanel } from "@/components/cloudflare/usage-panel";
import { PlatformCard } from "@/components/platform-card";
import { Alert } from "@/components/ui/alert";
import { Skeleton } from "@/components/ui/skeleton";
import { api } from "@/lib/api";
import type { CloudflareOverview, ControlOverview } from "@/lib/control";
import { useI18n } from "@/lib/i18n/context";

/**
 * The Cloudflare tab (console plan, stage 6): the connection to the Cloudflare account, today's
 * Workers AI usage and the R2 buckets. Since 2026-12-13 the account's API tokens are on the Keys
 * tab with every other key, and the gateway's Cloudflare providers and the model catalog are under
 * AI stack > Workers AI; this tab says so once it is connected.
 */
export default function CloudflarePage() {
  const { t, errorText } = useI18n();
  const [platforms, setPlatforms] = useState<ControlOverview | null>(null);
  const [cloudflare, setCloudflare] = useState<CloudflareOverview | null>(null);
  const [error, setError] = useState<unknown>(null);

  const load = useCallback(() => {
    Promise.all([
      api<ControlOverview>("/admin/control/overview"),
      api<CloudflareOverview>("/admin/control/cloudflare"),
    ])
      .then(([platformBody, cloudflareBody]) => {
        setPlatforms(platformBody);
        setCloudflare(cloudflareBody);
        setError(null);
      })
      .catch((err: unknown) => setError(err));
  }, []);

  useEffect(load, [load]);

  if (error && !platforms) return <Alert>{errorText(error)}</Alert>;
  if (!platforms || !cloudflare) return <Skeleton className="h-40 w-full" />;

  const row = platforms.platforms.find((p) => p.platform === "cloudflare");

  return (
    <div className="flex flex-col gap-5" data-testid="cloudflare-panel">
      <p className="text-[13px] text-muted">{t("settings.cloudflare.intro")}</p>
      {!platforms.vault_ready ? <Alert data-testid="vault-missing">{t("settings.vaultMissing")}</Alert> : null}

      <section aria-labelledby="cf-connection" className="flex flex-col gap-2">
        <h3 id="cf-connection" className="text-[13px] font-semibold tracking-[0.06em] text-faint uppercase">
          {t("settings.cloudflare.connection")}
        </h3>
        <div className="max-w-xl">
          {row ? <PlatformCard row={row} vaultReady={platforms.vault_ready} onChanged={load} /> : null}
        </div>
        {cloudflare.connected && !cloudflare.account_id ? (
          <Alert className="mb-0" data-testid="cf-needs-account">{t("settings.cloudflare.needAccount")}</Alert>
        ) : null}
      </section>

      {cloudflare.connected ? (
        <p className="text-[13px] text-muted" data-testid="cf-moved">
          {t("platform.cloudflare.moved")}{" "}
          <Link className="underline" href="/platform/keys">{t("settings.tab.keys")}</Link>
          {" · "}
          <Link className="underline" href="/ai/workers-ai">{t("nav.workersAi")}</Link>
        </p>
      ) : (
        <p className="text-[13px] text-muted" data-testid="cf-connect-first">{t("settings.cloudflare.connectFirst")}</p>
      )}
      {cloudflare.connected && cloudflare.account_id ? <UsagePanel /> : null}
      {cloudflare.connected && cloudflare.account_id ? <R2Panel /> : null}
    </div>
  );
}
