"use client";

import { useId, useState } from "react";

import { ConfirmDialog } from "@/components/confirm-dialog";
import { Input } from "@/components/ui/input";
import { api } from "@/lib/api";
import { useI18n } from "@/lib/i18n/context";
import type { PricingView } from "@/lib/types";

/**
 * WP-17 (D-BILL-18/20/25): a negotiated percentage off one workspace's web and desktop payments,
 * until removed. 1-90%; the larger of it and a running sale applies, never both. Super Admin only
 * (PUT /admin/workspaces/{id}/discount, idempotency-keyed by the dialog).
 */
export function DiscountAction({
  workspaceId,
  name,
  current,
  onDone,
}: {
  workspaceId: string;
  name: string;
  current?: number | null;
  onDone: (view: PricingView) => void;
}) {
  const { t } = useI18n();
  const [percent, setPercent] = useState(current ? String(current) : "");
  const [note, setNote] = useState("");
  const percentId = useId();
  const noteId = useId();
  return (
    <ConfirmDialog
      title={t("pricing.discountTitle", { name })}
      confirmText={t("pricing.discountWord")}
      label={t("pricing.discountFor", { name })}
      body={
        <div className="flex flex-col gap-1.5">
          <label htmlFor={percentId} className="text-[12.5px] font-medium text-muted">
            {t("pricing.percent")}
          </label>
          <Input id={percentId} inputMode="numeric" value={percent} onChange={(e) => setPercent(e.target.value)} />
          <label htmlFor={noteId} className="text-[12.5px] font-medium text-muted">
            {t("pricing.colNote")}
          </label>
          <Input id={noteId} value={note} maxLength={500} onChange={(e) => setNote(e.target.value)} />
          <p className="text-[12px] text-muted">{t("pricing.discountHelp")}</p>
        </div>
      }
      onConfirm={async () => {
        const value = Number(percent);
        if (!/^\d+$/.test(percent.trim()) || value < 1 || value > 90) {
          throw new Error(t("pricing.percentInvalid"));
        }
        const view = await api<PricingView>(`/admin/workspaces/${encodeURIComponent(workspaceId)}/discount`, {
          method: "PUT",
          body: JSON.stringify({ percent: value, note: note.trim() }),
        });
        onDone(view);
      }}
    >
      {current ? t("pricing.discountChange", { percent: current }) : t("pricing.discountSet")}
    </ConfirmDialog>
  );
}
