"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";

import { CloudflareProviders } from "@/components/cloudflare/providers-and-models";
import { ControlGate } from "@/components/control-gate";
import { Alert } from "@/components/ui/alert";
import { Skeleton } from "@/components/ui/skeleton";
import { api } from "@/lib/api";
import type { CloudflareOverview } from "@/lib/control";
import { useI18n } from "@/lib/i18n/context";

/**
 * AI stack > Workers AI (console plan, stage 6, C2): the gateway's Cloudflare providers (add,
 * replace, remove) and the model catalog they are added from. It sat on Settings > Cloudflare until
 * 2026-12-13; the connection itself stays on Platform > Cloudflare. Control-center calls, so the
 * page is behind the same Super Admin gate.
 */
function WorkersAi() {
  const { t, errorText } = useI18n();
  const [cloudflare, setCloudflare] = useState<CloudflareOverview | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [notice, setNotice] = useState<{ message: string; watched: boolean } | null>(null);

  const load = useCallback(() => {
    api<CloudflareOverview>("/admin/control/cloudflare")
      .then((body) => {
        setCloudflare(body);
        setError(null);
      })
      .catch((err: unknown) => setError(err));
  }, []);

  useEffect(load, [load]);

  if (error && !cloudflare) return <Alert>{errorText(error)}</Alert>;
  if (!cloudflare) return <Skeleton className="h-40 w-full" />;

  /** ``watched``: the change is a gateway deploy that is followed in History. */
  function done(message: string, watched = false) {
    setNotice({ message, watched });
    load();
  }

  return (
    <div className="flex flex-col gap-5" data-testid="workers-ai-panel">
      {notice ? (
        <p className="text-[13px] text-ok" role="status" data-testid="cloudflare-notice">
          {notice.message}
          {notice.watched ? (
            <>
              {" "}
              <Link className="underline" href="/history?source=changes" data-testid="cloudflare-changes-link">
                {t("settings.cloudflare.providers.seeChanges")}
              </Link>
            </>
          ) : null}
        </p>
      ) : null}
      {!cloudflare.connected || !cloudflare.account_id ? (
        <Alert className="mb-0" data-testid="workers-ai-connect-first">
          {t("ai.workersAi.connectFirst")}{" "}
          <Link className="underline" href="/platform/cloudflare">{t("settings.tab.cloudflare")}</Link>
        </Alert>
      ) : null}
      <CloudflareProviders overview={cloudflare} onDone={done} />
    </div>
  );
}

export default function WorkersAiPage() {
  return (
    <ControlGate title="nav.workersAi" sub="ai.workersAi.sub">
      <WorkersAi />
    </ControlGate>
  );
}
