"use client";

import Link from "next/link";
import { useEffect } from "react";

import { Button, buttonVariants } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { useI18n } from "@/lib/i18n/context";

/**
 * Route-level error boundary for every console page (UX-17). Without it, a page that threw while
 * rendering took the whole console with it; now the shell and its navigation stay, and only the
 * page's own area says what happened. It does not claim the failure changed nothing: a save sent
 * just before the error may still have landed, so it asks the operator to check first.
 */
export default function ConsoleError({ error, reset }: { error: Error & { digest?: string }; reset: () => void }) {
  const { t } = useI18n();

  useEffect(() => {
    // Kept for whoever reads the browser console; the page itself shows no stack or message text.
    console.error(error);
  }, [error]);

  return (
    <Card role="alert" data-testid="route-error" className="mx-auto mt-6 max-w-xl p-6">
      <h1 className="text-[17px] font-semibold">{t("route.errorTitle")}</h1>
      <p className="mt-2 text-[13.5px] text-muted">{t("route.errorBody")}</p>
      {error.digest ? (
        <p className="mt-2 text-[12px] text-faint">{t("route.errorRef", { digest: error.digest })}</p>
      ) : null}
      <div className="mt-5 flex flex-wrap gap-2">
        <Button onClick={() => reset()}>{t("route.retry")}</Button>
        <Link href="/" className={buttonVariants({ variant: "outline" })}>
          {t("route.home")}
        </Link>
      </div>
    </Card>
  );
}
