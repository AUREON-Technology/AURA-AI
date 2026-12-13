"use client";

import { useEffect, useState } from "react";
import { LoaderCircle } from "lucide-react";

import { Card } from "@/components/ui/card";
import { useI18n } from "@/lib/i18n/context";

// Where Google sends the step-up popup back (src/lib/control.ts). It hands the ID token to the
// console window that opened it -- on this origin only -- and closes. It reads nothing else and
// calls nothing: the opener redeems the token with the gateway.
//
// ADM-22: it used to render nothing, so a window that could not close itself (opened directly, or
// its opener gone) stayed blank. It now says what is happening and what to do.
type Phase = "working" | "done" | "no-opener" | "failed";

export default function StepUpCallback() {
  const { t } = useI18n();
  const [phase, setPhase] = useState<Phase>("working");

  useEffect(() => {
    const params = new URLSearchParams(window.location.hash.replace(/^#/, ""));
    const idToken = params.get("id_token");
    const error = params.get("error");
    // Drop the token from the address bar and history straight away.
    window.history.replaceState(null, "", window.location.pathname);
    if (!window.opener) {
      setPhase("no-opener");
      return;
    }
    window.opener.postMessage(
      { type: "aura-step-up", idToken: idToken ?? undefined, error: error ?? (idToken ? undefined : "no_token") },
      window.location.origin,
    );
    // Seen only if the browser keeps the window open.
    setPhase(idToken ? "done" : "failed");
    window.close();
  }, []);

  const message =
    phase === "working"
      ? t("stepUp.working")
      : phase === "done"
        ? t("stepUp.done")
        : phase === "failed"
          ? t("stepUp.failed")
          : t("stepUp.noOpener");

  return (
    <main className="grid min-h-screen place-items-center p-6">
      <Card className="w-full max-w-[400px] p-6">
        <h1 className="mb-2 text-base font-semibold">{t("stepUp.title")}</h1>
        <p role="status" aria-live="polite" className="flex items-start gap-2 text-[13.5px] text-muted">
          {phase === "working" ? (
            <LoaderCircle aria-hidden="true" className="mt-0.5 size-4 shrink-0 motion-safe:animate-spin" />
          ) : null}
          <span data-testid="step-up-message">{message}</span>
        </p>
      </Card>
    </main>
  );
}
