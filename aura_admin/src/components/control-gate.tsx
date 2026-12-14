"use client";

import { useMe } from "@/components/me-context";
import { Alert } from "@/components/ui/alert";
import { PageHeader } from "@/components/ui/page-header";
import { useI18n } from "@/lib/i18n/context";
import type { MessageKey } from "@/lib/i18n";

/**
 * The control center's gate (ADR-037), for every page that calls /admin/control/* (Platform, and
 * Monitoring and Workers AI, which moved to Health and AI stack). Only a Super Admin gets past it:
 * anyone else sees the page's heading and one line, and the page itself never renders, so it never
 * calls the gateway (which would refuse it anyway). The step-up holder those pages use is the
 * shell's (src/components/shell.tsx), so one grant serves every section.
 */
export function ControlGate({
  title,
  sub,
  children,
}: {
  title: MessageKey;
  sub?: MessageKey;
  children: React.ReactNode;
}) {
  const { t } = useI18n();
  const me = useMe();
  return (
    <>
      <PageHeader title={t(title)}>{sub ? t(sub) : null}</PageHeader>
      {me && !me.is_super_admin ? <Alert data-testid="settings-super-only">{t("settings.superAdminOnly")}</Alert> : null}
      {me?.is_super_admin ? children : null}
    </>
  );
}
