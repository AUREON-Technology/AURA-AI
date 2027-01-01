"use client";

import { useId, useState } from "react";

import { ConfirmDialog } from "@/components/confirm-dialog";
import { Input } from "@/components/ui/input";
import { api } from "@/lib/api";
import { useI18n } from "@/lib/i18n/context";
import type { PlanSummary, UserWorkspacePlan } from "@/lib/types";

/** Change one workspace's plan and seats (PUT /admin/workspaces/{id}/plan). */
export function PlanAction({
  row,
  plans,
  onDone,
}: {
  row: Pick<UserWorkspacePlan, "workspace_id" | "name" | "kind" | "plan" | "seats">;
  plans: Pick<PlanSummary, "id" | "workspace_kinds" | "min_seats" | "max_seats" | "tokens_per_user_per_month">[];
  onDone: () => void;
}) {
  const { t } = useI18n();
  const fitting = plans.filter((p) => p.workspace_kinds.includes(row.kind));
  const [planId, setPlanId] = useState(fitting.some((p) => p.id === row.plan) ? row.plan : (fitting[0]?.id ?? ""));
  const [seats, setSeats] = useState(String(row.seats));
  const planIdField = useId();
  const seatsField = useId();
  const chosen = fitting.find((p) => p.id === planId);
  return (
    <ConfirmDialog
      title={t("users.planTitle", { name: row.name })}
      confirmText={t("users.planWord")}
      label={t("users.changePlanFor", { name: row.name })}
      body={
        <div className="flex flex-col gap-1.5">
          <label htmlFor={planIdField} className="text-[12.5px] font-medium text-muted">
            {t("users.plan")}
          </label>
          <select
            id={planIdField}
            className="h-9 rounded-md border border-border bg-surface px-2 text-sm"
            value={planId}
            onChange={(e) => setPlanId(e.target.value)}
          >
            {fitting.map((p) => (
              <option key={p.id} value={p.id}>
                {p.id}
              </option>
            ))}
          </select>
          <label htmlFor={seatsField} className="mt-2 text-[12.5px] font-medium text-muted">
            {t("users.seats")}
          </label>
          <Input id={seatsField} inputMode="numeric" value={seats} onChange={(e) => setSeats(e.target.value)} />
          {chosen ? (
            <p className="text-[12px] text-muted">
              {t("users.planFacts", {
                min: chosen.min_seats,
                max: chosen.max_seats,
                tokens: chosen.tokens_per_user_per_month ? new Intl.NumberFormat().format(chosen.tokens_per_user_per_month) : t("users.noLimit"),
              })}
            </p>
          ) : null}
        </div>
      }
      onConfirm={async () => {
        const count = Number(seats);
        if (!chosen || !/^\d+$/.test(seats.trim()) || count < chosen.min_seats || count > chosen.max_seats) {
          throw new Error(t("users.seatsRange", { min: chosen?.min_seats ?? 1, max: chosen?.max_seats ?? 1 }));
        }
        await api(`/admin/workspaces/${encodeURIComponent(row.workspace_id)}/plan`, {
          method: "PUT",
          body: JSON.stringify({ plan: planId, seats: count }),
        });
        onDone();
      }}
    >
      {t("users.changePlan")}
    </ConfirmDialog>
  );
}
