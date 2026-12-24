"use client";

import { useEffect, useId, useState } from "react";

import { ConfirmDialog } from "@/components/confirm-dialog";
import { useMe } from "@/components/me-context";
import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Card } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { PageHeader } from "@/components/ui/page-header";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow, TableSkeleton } from "@/components/ui/table";
import { api } from "@/lib/api";
import { formatMoment } from "@/lib/dates";
import { useI18n } from "@/lib/i18n/context";
import type { MessageKey } from "@/lib/i18n";
import type { ChoiceModelRow, ModelChoicesView } from "@/lib/types";

// Which models people may pick for their chats (owner decision 2026-12-24,
// docs/plans/chat-model-picker_plan.md): any at or under both prices, less the ones hidden by hand. A
// model above the line is offered by raising the line, never by a switch on its row. Super Admin only
// (aura_core/api/model_choices.py).

const REASONS: Record<string, MessageKey> = {
  hidden: "chatModels.reasonHidden",
  above_price_line: "chatModels.reasonAbove",
  no_price: "chatModels.reasonNoPrice",
  no_daily_cap: "chatModels.reasonNoCap",
  price_problem: "chatModels.reasonPriceProblem",
  backup_only: "chatModels.reasonBackup",
  not_a_chat_model: "chatModels.reasonNotChat",
};

function usd(value: number): string {
  return `$${value.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 4 })}`;
}

function save(changes: Record<string, unknown>): Promise<ModelChoicesView> {
  return api<ModelChoicesView>("/admin/model-choices", { method: "PUT", body: JSON.stringify(changes) });
}

/** A price as typed: "2", "1.5" or "$10.00". Null when it is not one the server takes. */
function parsePrice(raw: string): number | null {
  const cleaned = raw.replace(/[\s$]/g, "");
  if (!/^\d{1,4}(\.\d{1,4})?$/.test(cleaned)) return null;
  const value = Number(cleaned);
  return value <= 1000 ? value : null;
}

function LinePreview({ view, input, output }: { view: ModelChoicesView; input: number | null; output: number | null }) {
  const { t } = useI18n();
  if (input === null || output === null) return null;
  const under = (m: ChoiceModelRow) => (m.input_usd_per_m ?? 0) <= input && (m.output_usd_per_m ?? 0) <= output;
  // Only models that a price decides: the others stay as they are whatever the line is.
  const decided = view.models.filter((m) => m.offered || m.reason === "above_price_line");
  const added = decided.filter((m) => !m.offered && under(m)).map((m) => m.name);
  const removed = decided.filter((m) => m.offered && !under(m)).map((m) => m.name);
  return (
    <p className="rounded-md bg-surface-variant px-3 py-2 text-[12.5px] text-muted" data-testid="chat-models-preview">
      {added.length === 0 && removed.length === 0 ? t("chatModels.previewSame") : null}
      {added.length > 0 ? t("chatModels.previewAdds", { names: added.join(", ") }) : null}{" "}
      {removed.length > 0 ? t("chatModels.previewRemoves", { names: removed.join(", ") }) : null}
    </p>
  );
}

function EditLine({ view, onDone }: { view: ModelChoicesView; onDone: (view: ModelChoicesView) => void }) {
  const { t } = useI18n();
  const id = useId();
  const [input, setInput] = useState(String(view.max_input_usd_per_m));
  const [output, setOutput] = useState(String(view.max_output_usd_per_m));
  const maxInput = parsePrice(input);
  const maxOutput = parsePrice(output);
  return (
    <ConfirmDialog
      title={t("chatModels.lineTitle")}
      confirmText={t("chatModels.lineWord")}
      size="md"
      body={
        <div className="flex flex-col gap-3">
          <div className="flex flex-col gap-1.5">
            <label htmlFor={`${id}-input`} className="text-[12.5px] font-medium text-muted">{t("chatModels.maxInput")}</label>
            <Input id={`${id}-input`} inputMode="decimal" dir="ltr" value={input} onChange={(e) => setInput(e.target.value)} />
          </div>
          <div className="flex flex-col gap-1.5">
            <label htmlFor={`${id}-output`} className="text-[12.5px] font-medium text-muted">{t("chatModels.maxOutput")}</label>
            <Input id={`${id}-output`} inputMode="decimal" dir="ltr" value={output} onChange={(e) => setOutput(e.target.value)} />
          </div>
          <LinePreview view={view} input={maxInput} output={maxOutput} />
        </div>
      }
      onConfirm={async () => {
        if (maxInput === null || maxOutput === null) throw new Error(t("chatModels.invalid"));
        onDone(await save({ max_input_usd_per_m: maxInput, max_output_usd_per_m: maxOutput }));
      }}
    >
      {t("chatModels.change")}
    </ConfirmDialog>
  );
}

function HideOrShow({ row, view, onDone }: {
  row: ChoiceModelRow; view: ModelChoicesView; onDone: (view: ModelChoicesView) => void;
}) {
  const { t } = useI18n();
  const hidden = view.models.filter((m) => m.hidden).map((m) => m.id);
  const next = row.hidden ? hidden.filter((id) => id !== row.id) : [...hidden, row.id];
  const action = row.hidden ? t("chatModels.show") : t("chatModels.hide");
  return (
    <ConfirmDialog
      title={t(row.hidden ? "chatModels.showTitle" : "chatModels.hideTitle", { model: row.name })}
      confirmText={t(row.hidden ? "chatModels.showWord" : "chatModels.hideWord")}
      label={`${action} ${row.name}`}
      onConfirm={async () => onDone(await save({ hidden: next }))}
    >
      {action}
    </ConfirmDialog>
  );
}

function LineCard({ view, onDone }: { view: ModelChoicesView; onDone: (view: ModelChoicesView) => void }) {
  const { t, lang } = useI18n();
  return (
    <Card className="mb-4 flex flex-wrap items-center justify-between gap-3 p-4" data-testid="chat-models-line">
      <div>
        <p className="text-[14px] font-medium">
          {t("chatModels.line", { input: usd(view.max_input_usd_per_m), output: usd(view.max_output_usd_per_m) })}
        </p>
        <p className="mt-1 text-[12px] text-muted">
          {view.updated_at && view.updated_by
            ? t("chatModels.updated", { when: formatMoment(view.updated_at, lang), who: view.updated_by })
            : t("chatModels.notChanged")}
        </p>
        {view.spend.map((s) => s.picks_cap_usd === null ? null : (
          <p key={s.account} className="mt-1 text-[12px] text-muted" data-testid={`chat-models-spend-${s.account}`}>
            {t("chatModels.spend", {
              account: s.account, used: usd(s.picks_spent_today_usd ?? 0), cap: usd(s.picks_cap_usd),
              total: usd(s.daily_cap_usd),
            })}
          </p>
        ))}
      </div>
      <EditLine key={`${view.max_input_usd_per_m}/${view.max_output_usd_per_m}`} view={view} onDone={onDone} />
    </Card>
  );
}

export default function ChatModelsPage() {
  const { t, errorText } = useI18n();
  const me = useMe();
  const [view, setView] = useState<ModelChoicesView | null>(null);
  const [error, setError] = useState<unknown>(null);
  const isSuper = Boolean(me?.is_super_admin);

  useEffect(() => {
    if (!isSuper) return;
    let live = true;
    api<ModelChoicesView>("/admin/model-choices")
      .then((body) => { if (live) setView(body); })
      .catch((err: unknown) => { if (live) setError(err); });
    return () => { live = false; };
  }, [isSuper]);

  return (
    <>
      <PageHeader title={t("nav.chatModels")}>{t("chatModels.sub")}</PageHeader>
      {me && !isSuper ? <Alert>{t("chatModels.superOnly")}</Alert> : null}
      {error ? <Alert>{errorText(error)}</Alert> : null}
      {view ? <LineCard view={view} onDone={setView} /> : null}
      {view?.problems.map((p) => (
        <Alert key={p.id}>{t("chatModels.problem", { model: p.id, problem: p.problem })}</Alert>
      ))}
      {isSuper ? (
        <Table data-testid="chat-models">
          <TableHeader>
            <TableRow>
              <TableHead>{t("chatModels.colModel")}</TableHead>
              <TableHead>{t("chatModels.colInput")}</TableHead>
              <TableHead>{t("chatModels.colOutput")}</TableHead>
              <TableHead>{t("chatModels.colAccount")}</TableHead>
              <TableHead>{t("chatModels.colShown")}</TableHead>
              <TableHead></TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {view === null && !error ? <TableSkeleton cols={6} /> : null}
            {view?.models.map((row) => (
              <TableRow key={row.id} data-testid={`chat-model-${row.id}`}>
                <TableCell>
                  <div className="font-medium"><bdi>{row.name}</bdi></div>
                  <div className="text-[12px] text-muted"><bdi>{row.model}</bdi></div>
                </TableCell>
                <TableCell>{row.input_usd_per_m === null ? t("chatModels.unpriced") : usd(row.input_usd_per_m)}</TableCell>
                <TableCell>{row.output_usd_per_m === null ? t("chatModels.unpriced") : usd(row.output_usd_per_m)}</TableCell>
                <TableCell>{row.account}</TableCell>
                <TableCell>
                  <Badge tone={row.offered ? "ok" : "neutral"}>
                    {row.offered ? t("chatModels.shown") : t("chatModels.notShown")}
                  </Badge>
                  <div className="mt-1 text-[11.5px] text-muted">
                    {row.reason
                      ? t(REASONS[row.reason] ?? "chatModels.reasonOther")
                      : t(row.reads_documents ? "chatModels.reads" : "chatModels.readsNot")}
                  </div>
                </TableCell>
                <TableCell>
                  <div className="flex justify-end">
                    {row.offered || row.hidden ? <HideOrShow row={row} view={view} onDone={setView} /> : null}
                  </div>
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      ) : null}
    </>
  );
}
