"use client";

import { useEffect, useId, useState } from "react";

import { ConfirmDialog } from "@/components/confirm-dialog";
import { useMe } from "@/components/me-context";
import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Input } from "@/components/ui/input";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { api } from "@/lib/api";
import { useI18n } from "@/lib/i18n/context";
import type { PlanToolCapRow, PlanToolCaps } from "@/lib/types";

const MAX_CALLS = 1_000_000;

function path(row: PlanToolCapRow) {
  return `/admin/plans/${encodeURIComponent(row.plan)}/tool-caps/${encodeURIComponent(row.tool)}`;
}

function SetCap({ row, onDone }: { row: PlanToolCapRow; onDone: (caps: PlanToolCaps) => void }) {
  const { t } = useI18n();
  const [value, setValue] = useState("");
  const inputId = useId();
  const target = `${row.plan} / ${row.tool}`;
  return (
    <ConfirmDialog
      title={t("tools.caps.setTitle", { target })}
      confirmText={t("tools.caps.setWord")}
      label={`${t("tools.caps.set")} ${target}`}
      body={
        <div className="flex flex-col gap-1.5">
          <label htmlFor={inputId} className="text-[12.5px] font-medium text-muted">
            {t("tools.caps.setLabel")}
          </label>
          <Input id={inputId} inputMode="numeric" value={value} onChange={(e) => setValue(e.target.value)} />
          <p className="text-[12px] text-muted">{t("tools.caps.setHelp")}</p>
        </div>
      }
      onConfirm={async () => {
        const cleaned = value.replace(/[\s,]/g, "");
        if (!/^\d+$/.test(cleaned) || Number(cleaned) > MAX_CALLS) throw new Error(t("tools.caps.invalid"));
        onDone(await api<PlanToolCaps>(path(row), { method: "PUT", body: JSON.stringify({ calls: Number(cleaned) }) }));
        setValue("");
      }}
    >
      {t("tools.caps.set")}
    </ConfirmDialog>
  );
}

function ResetCap({ row, onDone }: { row: PlanToolCapRow; onDone: (caps: PlanToolCaps) => void }) {
  const { t } = useI18n();
  const target = `${row.plan} / ${row.tool}`;
  return (
    <ConfirmDialog
      title={t("tools.caps.resetTitle", { target })}
      confirmText={t("tools.caps.resetWord")}
      label={`${t("tools.caps.reset")} ${target}`}
      onConfirm={async () => {
        onDone(await api<PlanToolCaps>(path(row), { method: "PUT", body: JSON.stringify({ calls: null }) }));
      }}
    >
      {t("tools.caps.reset")}
    </ConfirmDialog>
  );
}

/** A Super Admin's per-plan daily limits for the tools that spend the operator's search quota (WP-TL-08). */
export function PlanToolCapsPanel() {
  const { t, errorText } = useI18n();
  const me = useMe();
  const [data, setData] = useState<PlanToolCaps | null>(null);
  const [error, setError] = useState<unknown>(null);
  const isSuper = Boolean(me?.is_super_admin);

  useEffect(() => {
    if (!isSuper) return;
    api<PlanToolCaps>("/admin/plans/tool-caps").then(setData).catch((err: unknown) => setError(err));
  }, [isSuper]);

  if (!isSuper) {
    return <p className="mt-6 text-[13px] text-muted" data-testid="tool-caps-super-only">{t("tools.caps.superOnly")}</p>;
  }

  const operator = data
    ? Object.entries(data.operator_default).map(([tool, n]) => `${tool} ${n}`).join(", ") || t("tools.caps.operatorNone")
    : "";

  return (
    <section className="mt-8" aria-labelledby="tool-caps-title" data-testid="tool-caps">
      <h2 id="tool-caps-title" className="text-[15px] font-semibold">{t("tools.caps.title")}</h2>
      <p className="mb-3 text-[13px] text-muted">{t("tools.caps.sub")}</p>
      {error ? <Alert>{errorText(error)}</Alert> : null}
      {data ? (
        <>
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>{t("tools.caps.colPlan")}</TableHead>
                <TableHead>{t("tools.caps.colTool")}</TableHead>
                <TableHead>{t("tools.caps.colLimit")}</TableHead>
                <TableHead>{t("tools.caps.colSource")}</TableHead>
                <TableHead></TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {data.caps.map((row) => (
                <TableRow key={`${row.plan}:${row.tool}`} data-testid={`cap-${row.plan}-${row.tool}`}>
                  <TableCell className="font-medium">{row.plan}</TableCell>
                  <TableCell><code className="text-xs">{row.tool}</code></TableCell>
                  <TableCell data-testid="cap-value">
                    {row.calls === null ? t("tools.caps.unset")
                      : row.calls === 0 ? t("tools.caps.noCap")
                      : t("tools.caps.calls", { n: row.calls.toLocaleString("en-US") })}
                  </TableCell>
                  <TableCell>
                    <Badge tone={row.source === "console" ? "brand" : "neutral"}>
                      {row.source === "console" ? t("tools.caps.sourceConsole")
                        : row.source === "catalogue" ? t("tools.caps.sourceCatalogue")
                        : t("tools.caps.sourceNone")}
                    </Badge>
                  </TableCell>
                  <TableCell>
                    <div className="flex justify-end gap-1.5">
                      <SetCap row={row} onDone={setData} />
                      {row.source === "console" ? <ResetCap row={row} onDone={setData} /> : null}
                    </div>
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
          <p className="mt-2 text-[12.5px] text-muted">{t("tools.caps.operatorDefault", { value: operator })}</p>
        </>
      ) : null}
    </section>
  );
}
