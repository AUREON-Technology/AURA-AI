"use client";

import { useState } from "react";

import { ConfirmDialog } from "@/components/confirm-dialog";
import { api } from "@/lib/api";
import { useI18n } from "@/lib/i18n/context";

/**
 * For an email with no account: an account is made by signing in, so there is nothing to set up
 * until they have. Offers to email them to sign in once (POST /admin/users/invite-signin,
 * SuperAdmin only); nothing is created.
 */
export function InviteToSignIn({ email }: { email: string }) {
  const { t } = useI18n();
  const [sent, setSent] = useState<string | null>(null);
  return (
    <div className="mb-4 flex flex-wrap items-center justify-between gap-3 rounded-sm border border-border bg-surface px-3.5 py-2.5 text-[13.5px]" data-testid="invite-box">
      <div role="status">{sent === email ? t("invite.sent", { email }) : t("invite.notFound", { email })}</div>
      {sent === email ? null : (
        <ConfirmDialog
          title={t("invite.title", { email })}
          confirmText={t("invite.word")}
          onConfirm={async () => {
            await api("/admin/users/invite-signin", { method: "POST", body: JSON.stringify({ email }) });
            setSent(email);
          }}
        >
          {t("invite.button")}
        </ConfirmDialog>
      )}
    </div>
  );
}
