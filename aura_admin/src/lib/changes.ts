// How a control-center change (GET /admin/control/changes, ADR-037) reads in the console: the
// sentence for its action and the tone of its status. Shown by History, which replaced
// Settings > Changes on 2026-12-13.
import type { ChangeRow } from "@/lib/control";
import type { MessageKey, Vars } from "@/lib/i18n";

export const CHANGE_TONE: Record<ChangeRow["status"], "neutral" | "ok" | "warn" | "bad"> = {
  recorded: "neutral",
  watching: "warn",
  succeeded: "ok",
  rolling_back: "warn",
  rolled_back: "bad",
  failed: "bad",
};

const PLATFORM_ACTIONS = new Set(["connect", "replace_token", "disconnect"]);
const SERVICE_ACTIONS = new Set([
  "set_variables", "redeploy", "restart", "rollback",
  "space_variables", "space_secrets", "space_pause", "space_restart", "space_rebuild", "space_hardware", "space_sleep_time",
  "replace_key", "rotate_key", "revoke_key",
  "add_cloudflare_provider", "replace_cloudflare_provider", "remove_cloudflare_provider",
  "grafana_apply", "vector_snapshot", "vector_restore",
]);

/** What a change did, in the console's language: "Connected Railway", "Changed variables on gateway: X". */
export function changeText(row: ChangeRow, t: (key: MessageKey, vars?: Vars) => string): string {
  const platform = t(`settings.platform.${row.platform}` as MessageKey);
  if (PLATFORM_ACTIONS.has(row.action)) {
    return t(`settings.changes.action.${row.action}` as MessageKey, { platform });
  }
  if (SERVICE_ACTIONS.has(row.action)) {
    const service =
      typeof row.detail.slot === "string"
        ? row.detail.slot
        : typeof row.detail.provider === "string"
          ? row.detail.provider
          : typeof row.detail.service === "string"
            ? row.detail.service
            : row.target;
    const variables = Array.isArray(row.detail.variables)
      ? (row.detail.variables as { name?: string }[]).map((v) => v.name).filter(Boolean).join(", ")
      : "";
    const text = t(`settings.changes.action.${row.action}` as MessageKey, { service });
    return variables ? `${text}: ${variables}` : text;
  }
  return `${row.action} · ${row.target}`;
}
