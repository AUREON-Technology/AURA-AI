"use client";

import { ModelMonitorCard } from "@/components/model-monitor-card";
import { PageHeader } from "@/components/ui/page-header";
import { useI18n } from "@/lib/i18n/context";

/** Health > Model monitor: the drift card that sat at the bottom of Models until 2026-12-13. */
export default function ModelMonitorPage() {
  const { t } = useI18n();
  return (
    <>
      <PageHeader title={t("nav.modelMonitor")}>{t("health.modelMonitor.sub")}</PageHeader>
      <ModelMonitorCard />
    </>
  );
}
