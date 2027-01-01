"use client";

import { Badge, type BadgeProps } from "@/components/ui/badge";
import { useI18n } from "@/lib/i18n/context";
import type { MessageKey } from "@/lib/i18n";
import type { CareSeverity } from "@/lib/types";

export const SEVERITIES: CareSeverity[] = ["critical", "high", "medium", "low"];

export const SEVERITY_LABEL: Record<CareSeverity, MessageKey> = {
  critical: "care.critical",
  high: "care.high",
  medium: "care.medium",
  low: "care.low",
};

const TONE: Record<CareSeverity, BadgeProps["tone"]> = { critical: "bad", high: "bad", medium: "warn", low: "neutral" };

export function SeverityBadge({ severity }: { severity: CareSeverity }) {
  const { t } = useI18n();
  return <Badge tone={TONE[severity]} dot={severity === "critical"}>{t(SEVERITY_LABEL[severity])}</Badge>;
}
