"use client";

import { useCallback, useEffect, useState } from "react";
import { FileText, HardDrive, Image as ImageIcon, Video } from "lucide-react";

import { ControlGate } from "@/components/control-gate";
import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Metric, MetricGrid } from "@/components/ui/metric";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TableBody, TableCell, TableEmpty, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { api } from "@/lib/api";
import { formatDay } from "@/lib/dates";
import type { Lang, MessageKey } from "@/lib/i18n";
import { useI18n } from "@/lib/i18n/context";
import type { GeneratedMediaOverview, GeneratedMediaPlan, GeneratedMediaSwitch } from "@/lib/types";

/** Western digits in both languages (owner decision 7, as src/lib/dates.ts). */
function numberLocale(lang: Lang): string {
  return lang === "ar" ? "ar-EG-u-nu-latn" : "en-US";
}

function formatCount(value: number, lang: Lang): string {
  return new Intl.NumberFormat(numberLocale(lang)).format(value);
}

function formatUsd(value: number, lang: Lang): string {
  return new Intl.NumberFormat(numberLocale(lang), { style: "currency", currency: "USD", minimumFractionDigits: 2 }).format(value);
}

const UNITS = ["B", "KB", "MB", "GB", "TB"];

/** 1536 -> "1.5 KB" (binary steps, one decimal under 10). */
function formatBytes(bytes: number, lang: Lang): string {
  let value = Math.max(0, bytes);
  let unit = 0;
  while (value >= 1024 && unit < UNITS.length - 1) {
    value /= 1024;
    unit += 1;
  }
  const digits = unit === 0 || value >= 10 ? 0 : 1;
  return `${new Intl.NumberFormat(numberLocale(lang), { maximumFractionDigits: digits }).format(value)} ${UNITS[unit]}`;
}

type SwitchKey = "files" | "images" | "code_files" | "videos";

/**
 * The tiles: code files and made videos share one tile, since both run in the cloud sandbox; it is
 * on only when both switches are.
 */
const TILES: { id: string; keys: SwitchKey[]; label: MessageKey }[] = [
  { id: "files", keys: ["files"], label: "media.switch.files" },
  { id: "images", keys: ["images"], label: "media.switch.images" },
  { id: "code_files", keys: ["code_files", "videos"], label: "media.switch.codeFiles" },
];

/** One kind of made media: its state as a word with a colour, and why when it is off. */
function StatusTile({
  testId,
  label,
  state,
  note,
}: {
  testId: string;
  label: string;
  state: "on" | "off" | "not_built";
  note: string;
}) {
  const { t } = useI18n();
  const tone = state === "on" ? "ok" : state === "off" ? "warn" : "neutral";
  const word = state === "on" ? t("media.on") : state === "off" ? t("media.off") : t("media.notBuilt");
  return (
    <li className="rounded-md border border-line bg-surface p-4 shadow-card" data-testid={testId} data-state={state}>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <span className="text-[13.5px] font-semibold">{label}</span>
        <Badge tone={tone} dot>
          {word}
        </Badge>
      </div>
      <p className="mt-2 text-[12.5px] break-words text-muted">{note}</p>
    </li>
  );
}

function switchNote(entries: GeneratedMediaSwitch[], t: (key: MessageKey) => string): string {
  const off = entries.filter((entry) => !entry.on);
  if (off.length === 0) return t("media.onNote");
  const reasons = [...new Set(off.map((entry) => entry.reason?.trim()).filter((reason): reason is string => Boolean(reason)))];
  return reasons.length ? reasons.join(" ") : t("media.offNoReason");
}

function limitText(value: number | null, lang: Lang, t: (key: MessageKey) => string): string {
  return value === null ? t("media.noLimit") : formatCount(value, lang);
}

function PlansTable({ plans }: { plans: Record<string, GeneratedMediaPlan> }) {
  const { t, lang } = useI18n();
  const rows = Object.entries(plans);
  return (
    <section className="mt-8" aria-labelledby="media-plans-title">
      <h2 id="media-plans-title" className="text-[15px] font-semibold">{t("media.plans")}</h2>
      <p className="mb-3 text-[13px] text-muted">{t("media.plans.note")}</p>
      <Table data-testid="media-plans">
        <TableHeader>
          <TableRow>
            <TableHead>{t("media.col.plan")}</TableHead>
            <TableHead>{t("media.col.files")}</TableHead>
            <TableHead>{t("media.col.images")}</TableHead>
            <TableHead>{t("media.col.videos")}</TableHead>
            <TableHead>{t("media.col.storage")}</TableHead>
            <TableHead>{t("media.col.retention")}</TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {rows.length === 0 ? <TableEmpty colSpan={6}>{t("media.plansEmpty")}</TableEmpty> : null}
          {rows.map(([plan, row]) => (
            <TableRow key={plan} data-testid={`media-plan-${plan}`}>
              <TableCell className="font-medium">{plan}</TableCell>
              <TableCell>{limitText(row.files, lang, t)}</TableCell>
              <TableCell>{limitText(row.images, lang, t)}</TableCell>
              <TableCell>{limitText(row.videos, lang, t)}</TableCell>
              <TableCell>{row.storage_bytes === null ? t("media.noLimit") : formatBytes(row.storage_bytes, lang)}</TableCell>
              <TableCell>
                {row.retention_days === null
                  ? t("media.untilDeleted")
                  : t("media.keptDays", { n: formatCount(row.retention_days, lang) })}
              </TableCell>
            </TableRow>
          ))}
        </TableBody>
      </Table>
    </section>
  );
}

function GeneratedMedia() {
  const { t, lang, errorText } = useI18n();
  const [data, setData] = useState<GeneratedMediaOverview | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [loading, setLoading] = useState(true);

  const load = useCallback(() => {
    setLoading(true);
    api<GeneratedMediaOverview>("/admin/generated-media")
      .then((body) => {
        setData(body);
        setError(null);
      })
      .catch((err: unknown) => setError(err))
      .finally(() => setLoading(false));
  }, []);

  useEffect(load, [load]);

  if (error && !data) {
    return (
      <Alert data-testid="media-error">
        <p>{t("media.loadFailed")} {errorText(error)}</p>
        <Button className="mt-2" size="sm" onClick={load} disabled={loading}>
          {t("route.retry")}
        </Button>
      </Alert>
    );
  }
  if (!data) {
    return (
      <div className="flex flex-col gap-3" aria-busy="true" data-testid="media-loading">
        <Skeleton className="h-24 w-full" />
        <Skeleton className="h-40 w-full" />
      </div>
    );
  }

  const { switches, month, reports } = data;

  return (
    <div data-testid="generated-media">
      {error ? (
        <Alert>
          {t("media.loadFailed")} {errorText(error)}
        </Alert>
      ) : null}

      <section aria-labelledby="media-switches-title">
        <h2 id="media-switches-title" className="text-[15px] font-semibold">{t("media.switches")}</h2>
        <p className="mb-3 text-[13px] text-muted">{t("media.switches.sub")}</p>
        <ul className="grid gap-2.5 desk:grid-cols-2" data-testid="media-switches">
          {TILES.map(({ id, keys, label }) => {
            const entries = keys.map((key) => switches[key]);
            return (
              <StatusTile
                key={id}
                testId={`media-switch-${id}`}
                label={t(label)}
                state={entries.every((entry) => entry.on) ? "on" : "off"}
                note={switchNote(entries, t)}
              />
            );
          })}
          <StatusTile
            testId="media-switch-ai_video"
            label={t("media.switch.aiVideo")}
            state="not_built"
            note={t("media.aiVideoNote")}
          />
        </ul>
      </section>

      <PlansTable plans={data.plans} />

      <section className="mt-8" aria-labelledby="media-month-title" data-testid="media-month">
        <h2 id="media-month-title" className="text-[15px] font-semibold">{t("media.month")}</h2>
        <p className="mb-3 text-[13px] text-muted">{t("media.month.sub", { period: month.period })}</p>
        <MetricGrid>
          <Metric index={0} icon={FileText} label={t("media.month.files")} value={formatCount(month.files, lang)} />
          <Metric
            index={1}
            icon={ImageIcon}
            label={t("media.month.images")}
            value={
              <>
                {formatCount(month.images, lang)}
                <span className="mt-1 block text-[12.5px] font-medium tracking-normal text-muted" data-testid="media-image-cost">
                  {t("media.month.imageCost", { cost: formatUsd(month.image_cost_usd, lang) })}
                </span>
              </>
            }
          />
          <Metric index={2} icon={Video} label={t("media.month.videos")} value={formatCount(month.videos, lang)} />
          <Metric index={3} icon={HardDrive} label={t("media.month.stored")} value={formatBytes(month.stored_bytes, lang)} />
        </MetricGrid>
      </section>

      <section className="mt-8" aria-labelledby="media-reports-title">
        <h2 id="media-reports-title" className="text-[15px] font-semibold">{t("media.reports")}</h2>
        <p className="mb-3 text-[13px] text-muted">{t("media.reports.sub")}</p>
        <Table data-testid="media-reports">
          <TableHeader>
            <TableRow>
              <TableHead>{t("media.col.date")}</TableHead>
              <TableHead>{t("media.col.kind")}</TableHead>
              <TableHead>{t("media.col.reason")}</TableHead>
              <TableHead>{t("media.col.file")}</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {reports.length === 0 ? <TableEmpty colSpan={4}>{t("media.reportsEmpty")}</TableEmpty> : null}
            {reports.map((row) => (
              <TableRow key={row.id} data-testid={`media-report-${row.id}`}>
                <TableCell className="whitespace-nowrap">{formatDay(row.created_at, lang)}</TableCell>
                <TableCell>
                  <Badge tone={row.kind === "refusal" ? "bad" : "warn"}>
                    {row.kind === "refusal" ? t("media.kind.refusal") : t("media.kind.report")}
                  </Badge>
                </TableCell>
                <TableCell className="max-w-md break-words">{row.reason || "—"}</TableCell>
                <TableCell>{row.file_id ? <code className="text-xs" dir="ltr">{row.file_id}</code> : "—"}</TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </section>
    </div>
  );
}

export default function GeneratedMediaPage() {
  return (
    <ControlGate title="nav.generatedMedia" sub="media.sub">
      <GeneratedMedia />
    </ControlGate>
  );
}
