"use client";

import { useEffect, useId, useState } from "react";

import { ConfirmDialog } from "@/components/confirm-dialog";
import { useMe } from "@/components/me-context";
import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Input } from "@/components/ui/input";
import { PageHeader } from "@/components/ui/page-header";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow, TableSkeleton } from "@/components/ui/table";
import { api } from "@/lib/api";
import { formatMoment } from "@/lib/dates";
import { useI18n } from "@/lib/i18n/context";
import type { MessageKey } from "@/lib/i18n";
import type { PlanLimitFigures, PlanLimitRow, PlanLimitsView } from "@/lib/types";

// Each plan's daily, hourly and monthly limits (owner decision 2026-12-20,
// docs/plans/context-meter-daily-limits_plan.md). A day refills at midnight in AURA_LIMITS_DAY_TZ; one
// clock hour may use at most hour_share_percent of the day; the month is a ceiling. Every route is
// Super Admin only (aura_core/api/admin_plans.py).

type NumberField = Exclude<keyof PlanLimitFigures, "coding_tokens_per_user_per_month">;

const FIELDS: { key: NumberField; label: MessageKey }[] = [
  { key: "messages_per_day", label: "planLimits.fieldMessagesDay" },
  { key: "hour_share_percent", label: "planLimits.fieldShare" },
  { key: "tokens_per_user_per_day", label: "planLimits.fieldTokensDay" },
  { key: "messages_per_month", label: "planLimits.fieldMessagesMonth" },
  { key: "tokens_per_user_per_month", label: "planLimits.fieldTokensMonth" },
];

// The one figure that may be left empty: then coding uses the chat tokens (2026-12-28,
// docs/plans/usable-plan-limits_plan.md).
const CODING = "coding_tokens_per_user_per_month";

const clean = (value: string | undefined) => (value ?? "").replace(/[\s,]/g, "");

const n = (value: number) => value.toLocaleString("en-US");

/** The most one clock hour may use of a day: the share of it, rounded up; 0 when there is no hourly limit. */
function hourAllowance(day: number, share: number): number {
  if (day <= 0 || share <= 0 || share >= 100) return 0;
  return Math.max(1, Math.ceil((day * share) / 100));
}

function parse(values: Record<string, string>): PlanLimitFigures | null {
  const out: Partial<PlanLimitFigures> = {};
  for (const { key } of FIELDS) {
    const cleaned = clean(values[key]);
    if (!/^\d+$/.test(cleaned)) return null;
    out[key] = Number(cleaned);
  }
  if ((out.hour_share_percent ?? 0) > 100) return null;
  const coding = clean(values[CODING]);
  if (coding !== "" && !/^\d+$/.test(coding)) return null;
  out[CODING] = coding === "" ? null : Number(coding);
  return out as PlanLimitFigures;
}

function Preview({ figures }: { figures: PlanLimitFigures | null }) {
  const { t } = useI18n();
  if (!figures) return null;
  const day = figures.messages_per_day;
  const hour = hourAllowance(day, figures.hour_share_percent);
  const text = day === 0 ? t("planLimits.previewNoDay")
    : hour === 0 ? t("planLimits.previewNoHour", { day: n(day) })
    : t("planLimits.preview", { hour: n(hour), day: n(day) });
  return <p className="rounded-md bg-surface-variant px-3 py-2 text-[12.5px] text-muted" data-testid="plan-limits-preview">{text}</p>;
}

function EditLimits({ row, onDone }: { row: PlanLimitRow; onDone: (view: PlanLimitsView) => void }) {
  const { t } = useI18n();
  const baseId = useId();
  const [values, setValues] = useState<Record<string, string>>(
    {
      ...Object.fromEntries(FIELDS.map(({ key }) => [key, String(row.limits[key])])),
      [CODING]: row.limits[CODING] == null ? "" : String(row.limits[CODING]),
    },
  );
  return (
    <ConfirmDialog
      title={t("planLimits.editTitle", { plan: row.plan })}
      confirmText={t("planLimits.editWord")}
      label={`${t("planLimits.edit")} ${row.plan}`}
      size="md"
      contentClassName="max-h-[82vh] overflow-y-auto"
      body={
        <div className="flex flex-col gap-3">
          {FIELDS.map(({ key, label }) => (
            <div key={key} className="flex flex-col gap-1.5">
              <label htmlFor={`${baseId}-${key}`} className="text-[12.5px] font-medium text-muted">{t(label)}</label>
              <Input
                id={`${baseId}-${key}`}
                inputMode="numeric"
                value={values[key]}
                onChange={(e) => setValues((v) => ({ ...v, [key]: e.target.value }))}
              />
            </div>
          ))}
          <div className="flex flex-col gap-1.5">
            <label htmlFor={`${baseId}-coding`} className="text-[12.5px] font-medium text-muted">{t("planLimits.fieldCoding")}</label>
            <Input
              id={`${baseId}-coding`}
              inputMode="numeric"
              aria-describedby={`${baseId}-coding-help`}
              value={values[CODING]}
              onChange={(e) => setValues((v) => ({ ...v, [CODING]: e.target.value }))}
            />
            <p id={`${baseId}-coding-help`} className="text-[12px] text-muted">{t("planLimits.codingHelp")}</p>
          </div>
          <p className="text-[12px] text-muted">{t("planLimits.help")}</p>
          <Preview figures={parse(values)} />
        </div>
      }
      onConfirm={async () => {
        const figures = parse(values);
        if (!figures) throw new Error(t("planLimits.invalid"));
        onDone(await api<PlanLimitsView>(`/admin/plans/${encodeURIComponent(row.plan)}/limits`, {
          method: "PUT",
          body: JSON.stringify(figures),
        }));
      }}
    >
      {t("planLimits.edit")}
    </ConfirmDialog>
  );
}

function ResetLimits({ row, onDone }: { row: PlanLimitRow; onDone: (view: PlanLimitsView) => void }) {
  const { t } = useI18n();
  return (
    <ConfirmDialog
      title={t("planLimits.resetTitle", { plan: row.plan })}
      confirmText={t("planLimits.resetWord")}
      label={`${t("planLimits.reset")} ${row.plan}`}
      onConfirm={async () => {
        onDone(await api<PlanLimitsView>(`/admin/plans/${encodeURIComponent(row.plan)}/limits`, { method: "DELETE" }));
      }}
    >
      {t("planLimits.reset")}
    </ConfirmDialog>
  );
}

export default function PlanLimitsPage() {
  const { t, errorText, lang } = useI18n();
  const me = useMe();
  const [view, setView] = useState<PlanLimitsView | null>(null);
  const [error, setError] = useState<unknown>(null);
  const isSuper = Boolean(me?.is_super_admin);

  useEffect(() => {
    if (!isSuper) return;
    api<PlanLimitsView>("/admin/plans/limits").then(setView).catch((err: unknown) => setError(err));
  }, [isSuper]);

  return (
    <>
      <PageHeader title={t("nav.planLimits")}>{t("planLimits.sub")}</PageHeader>
      {me && !isSuper ? <Alert>{t("planLimits.superOnly")}</Alert> : null}
      {error ? <Alert>{errorText(error)}</Alert> : null}
      {view ? <p className="mb-3 text-[13px] text-muted" data-testid="plan-limits-tz">{t("planLimits.dayTz", { tz: view.day_tz })}</p> : null}
      {isSuper ? (
        <Table data-testid="plan-limits">
          <TableHeader>
            <TableRow>
              <TableHead>{t("planLimits.colPlan")}</TableHead>
              <TableHead>{t("planLimits.colDay")}</TableHead>
              <TableHead>{t("planLimits.colHour")}</TableHead>
              <TableHead>{t("planLimits.colMonth")}</TableHead>
              <TableHead>{t("planLimits.colSource")}</TableHead>
              <TableHead></TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {view === null && !error ? <TableSkeleton cols={6} /> : null}
            {view?.plans.map((row) => {
              const l = row.limits;
              const messages = (count: number) => count === 0 ? t("planLimits.noLimit")
                : row.messages_pooled_per_seat ? t("planLimits.messagesPerSeat", { n: n(count) })
                : t("planLimits.messages", { n: n(count) });
              const tokens = (count: number) => count === 0 ? t("planLimits.noLimit") : t("planLimits.tokens", { n: n(count) });
              const hourMessages = hourAllowance(l.messages_per_day, l.hour_share_percent);
              const hourTokens = hourAllowance(l.tokens_per_user_per_day, l.hour_share_percent);
              return (
                <TableRow key={row.plan} data-testid={`plan-limits-${row.plan}`}>
                  <TableCell className="font-medium">{row.plan}</TableCell>
                  <TableCell data-testid="plan-limits-day">
                    <div>
                      {l.messages_per_day > 0 && row.messages_pooled_per_seat
                        ? t("planLimits.messagesPerMember", { n: n(l.messages_per_day) }) : messages(l.messages_per_day)}
                    </div>
                    <div className="text-[12px] text-muted">{tokens(l.tokens_per_user_per_day)}</div>
                  </TableCell>
                  <TableCell data-testid="plan-limits-hour">
                    {hourMessages === 0 && hourTokens === 0 ? t("planLimits.noHourly")
                      : t("planLimits.share", { pct: l.hour_share_percent, messages: n(hourMessages), tokens: n(hourTokens) })}
                  </TableCell>
                  <TableCell data-testid="plan-limits-month">
                    <div>{messages(l.messages_per_month)}</div>
                    <div className="text-[12px] text-muted">{tokens(l.tokens_per_user_per_month)}</div>
                    <div className="text-[12px] text-muted" data-testid="plan-limits-coding">
                      {l[CODING] == null ? t("planLimits.codingShared")
                        : l[CODING] === 0 ? t("planLimits.codingNoLimit")
                        : t("planLimits.codingTokens", { n: n(l[CODING]) })}
                    </div>
                  </TableCell>
                  <TableCell>
                    <Badge tone={row.source === "console" ? "brand" : "neutral"}>
                      {row.source === "console" ? t("planLimits.sourceConsole") : t("planLimits.sourceCatalogue")}
                    </Badge>
                    {row.updated_at && row.updated_by ? (
                      <div className="mt-1 text-[11.5px] text-muted">
                        {t("planLimits.updated", { when: formatMoment(row.updated_at, lang), who: row.updated_by })}
                      </div>
                    ) : null}
                  </TableCell>
                  <TableCell>
                    <div className="flex justify-end gap-1.5">
                      <EditLimits key={JSON.stringify(row.limits)} row={row} onDone={setView} />
                      {row.source === "console" ? <ResetLimits row={row} onDone={setView} /> : null}
                    </div>
                  </TableCell>
                </TableRow>
              );
            })}
          </TableBody>
        </Table>
      ) : null}
    </>
  );
}
