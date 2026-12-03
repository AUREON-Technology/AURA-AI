"use client";

import { ExternalLink } from "lucide-react";

import { buttonVariants } from "@/components/ui/button";
import { Card, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { grafanaHref } from "@/lib/grafana";
import { useI18n } from "@/lib/i18n/context";

export function GrafanaFrame({ title, uid }: { title: string; uid: string }) {
  const { t } = useI18n();
  const embed = process.env.NEXT_PUBLIC_GRAFANA_EMBED === "1";
  // Both variables are named literally so Next inlines them at build time.
  const src = grafanaHref(uid, {
    embed: process.env.NEXT_PUBLIC_GRAFANA_EMBED,
    base: process.env.NEXT_PUBLIC_GRAFANA_BASE_URL,
  });
  if (!src) return null;
  return (
    <Card className="mt-4">
      <CardHeader className={embed ? undefined : "mb-0 items-center"}>
        <div className="min-w-0">
          <CardTitle>{title}</CardTitle>
          <CardDescription>
            {t("grafana.dashboard")} <code className="text-xs">{uid}</code>
          </CardDescription>
        </div>
        <a className={buttonVariants({ size: "sm" })} href={src} target="_blank" rel="noreferrer">
          {t("grafana.open")}
          <ExternalLink aria-hidden="true" className="rtl:-scale-x-100" />
        </a>
      </CardHeader>
      {embed ? (
        <iframe
          className="h-[420px] w-full rounded-sm border border-line bg-black"
          title={title}
          src={src}
        />
      ) : null}
    </Card>
  );
}
