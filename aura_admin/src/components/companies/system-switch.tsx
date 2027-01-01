"use client";

import { ConfirmDialog } from "@/components/confirm-dialog";
import { api } from "@/lib/api";
import { useI18n } from "@/lib/i18n/context";

/** Turn a connected system off (its chat answers nobody) or on again. Nothing is deleted. */
export function SystemSwitch({
  slug,
  name,
  state,
  onDone,
}: {
  slug: string;
  name: string;
  state: "active" | "disabled" | "legacy";
  onDone: (notice: string) => void;
}) {
  const { t } = useI18n();
  const off = state === "disabled";

  // A refusal is thrown to the confirm dialog, which shows it.
  async function change() {
    await api(`/admin/companies/${encodeURIComponent(slug)}`, {
      method: "PATCH",
      body: JSON.stringify({ state: off ? "active" : "disabled" }),
    });
    onDone(t(off ? "companies.enabledNote" : "companies.disabledNote", { name }));
  }

  return off ? (
    <ConfirmDialog
      label={t("companies.enableLabel", { name })}
      title={t("companies.enableTitle", { name })}
      confirmText={t("companies.enableWord")}
      onConfirm={change}
    >
      {t("companies.enable")}
    </ConfirmDialog>
  ) : (
    <ConfirmDialog
      danger
      label={t("companies.disableLabel", { name })}
      title={t("companies.disableTitle", { name })}
      confirmText={t("companies.disableWord")}
      onConfirm={change}
    >
      {t("companies.disable")}
    </ConfirmDialog>
  );
}
