"use client";

import { useEffect, useState } from "react";

import { ConfirmDialog } from "@/components/confirm-dialog";
import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Card, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow, TableSkeleton } from "@/components/ui/table";
import { api } from "@/lib/api";
import { formatMoment } from "@/lib/dates";
import { useI18n } from "@/lib/i18n/context";
import type { MessageKey } from "@/lib/i18n";
import type { ClientMinBuildRow, ClientPlatform, ClientUpdatePolicyView } from "@/lib/types";

// The lowest installed app build each platform may still use (2026-12-21). An older app gets
// 426 client_update_required from the gateway and shows its update screen. Every route is Super Admin
// only (aura_core/api/client_updates.py); the Platform layout's gate already keeps anyone else out.

const MAX_BUILD = 2_147_483_647;

const PLATFORM_LABEL: Record<ClientPlatform, MessageKey> = {
  android: "appVersions.platform.android",
  windows: "appVersions.platform.windows",
  linux: "appVersions.platform.linux",
  macos: "appVersions.platform.macos",
  ios: "appVersions.platform.ios",
};

const SOURCE_LABEL: Record<ClientMinBuildRow["source"], MessageKey> = {
  console: "appVersions.sourceConsole",
  environment: "appVersions.sourceEnvironment",
  none: "appVersions.sourceNone",
};

/** The box's value as a build (null: no minimum), or undefined when it is not a valid one. */
function parseBuild(raw: string): number | null | undefined {
  const cleaned = raw.replace(/[\s,]/g, "");
  if (cleaned === "") return null;
  if (!/^\d+$/.test(cleaned)) return undefined;
  const value = Number(cleaned);
  if (value < 1 || value > MAX_BUILD) return undefined;
  return value;
}

function draftsFrom(view: ClientUpdatePolicyView): Record<string, string> {
  return Object.fromEntries(view.platforms.map((row) => [row.platform, row.console_min_build === null ? "" : String(row.console_min_build)]));
}

export default function AppVersionsPage() {
  const { t, errorText, lang } = useI18n();
  const [view, setView] = useState<ClientUpdatePolicyView | null>(null);
  const [drafts, setDrafts] = useState<Record<string, string>>({});
  const [error, setError] = useState<unknown>(null);
  const [saved, setSaved] = useState(false);

  useEffect(() => {
    // React runs this twice in development: a late first answer must not clear what was typed since.
    let live = true;
    api<ClientUpdatePolicyView>("/admin/client/update-policy")
      .then((body) => {
        if (!live) return;
        setView(body);
        setDrafts(draftsFrom(body));
      })
      .catch((err: unknown) => { if (live) setError(err); });
    return () => { live = false; };
  }, []);

  // What Save would send: only the platforms whose box differs from the console's figure.
  const changes: { platform: ClientPlatform; from: number | null; to: number | null }[] = [];
  let invalid = false;
  for (const row of view?.platforms ?? []) {
    const parsed = parseBuild(drafts[row.platform] ?? "");
    if (parsed === undefined) invalid = true;
    else if (parsed !== row.console_min_build) changes.push({ platform: row.platform, from: row.console_min_build, to: parsed });
  }
  const show = (build: number | null) => (build === null ? t("appVersions.none") : String(build));

  return (
    <Card data-testid="app-versions">
      <CardHeader>
        <div>
          <CardTitle>{t("appVersions.title")}</CardTitle>
          <CardDescription>{t("appVersions.sub")}</CardDescription>
        </div>
      </CardHeader>
      {error ? <Alert>{errorText(error)}</Alert> : null}
      <Table>
        <TableHeader>
          <TableRow>
            <TableHead>{t("appVersions.colPlatform")}</TableHead>
            <TableHead>{t("appVersions.colMinBuild")}</TableHead>
            <TableHead>{t("appVersions.colSource")}</TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {view === null && !error ? <TableSkeleton cols={3} /> : null}
          {view?.platforms.map((row) => {
            const label = t(PLATFORM_LABEL[row.platform]);
            const bad = parseBuild(drafts[row.platform] ?? "") === undefined;
            return (
              <TableRow key={row.platform} data-testid={`app-versions-${row.platform}`}>
                <TableCell className="font-medium">{label}</TableCell>
                <TableCell>
                  <Input
                    dir="ltr"
                    inputMode="numeric"
                    className="w-40"
                    aria-label={t("appVersions.inputLabel", { platform: label })}
                    aria-invalid={bad || undefined}
                    placeholder={t("appVersions.placeholder")}
                    value={drafts[row.platform] ?? ""}
                    onChange={(e) => {
                      setSaved(false);
                      setDrafts((d) => ({ ...d, [row.platform]: e.target.value }));
                    }}
                  />
                  {row.environment_min_build !== null ? (
                    <div className="mt-1 text-[11.5px] text-muted">
                      {t("appVersions.envDefault", { build: row.environment_min_build, name: row.platform.toUpperCase() })}
                    </div>
                  ) : null}
                </TableCell>
                <TableCell>
                  <span data-testid="app-versions-source">
                    <Badge tone={row.source === "console" ? "brand" : "neutral"}>
                      {row.source === "none" ? t(SOURCE_LABEL.none) : `${t(SOURCE_LABEL[row.source])}: ${row.min_build}`}
                    </Badge>
                  </span>
                  {row.updated_at && row.updated_by ? (
                    <div className="mt-1 text-[11.5px] text-muted">
                      {t("appVersions.updated", { when: formatMoment(row.updated_at, lang), who: row.updated_by })}
                    </div>
                  ) : null}
                </TableCell>
              </TableRow>
            );
          })}
        </TableBody>
      </Table>
      {view ? (
        <div className="mt-4 flex flex-wrap items-center gap-3">
          <ConfirmDialog
            title={t("appVersions.confirmTitle")}
            confirmText={t("appVersions.saveWord")}
            disabled={invalid || changes.length === 0}
            body={
              <div className="flex flex-col gap-2 text-[13px]">
                <p className="text-muted">{t("appVersions.confirmBody")}</p>
                <ul className="list-disc ps-5" data-testid="app-versions-changes">
                  {changes.map((c) => (
                    <li key={c.platform}>
                      {t("appVersions.change", { platform: t(PLATFORM_LABEL[c.platform]), from: show(c.from), to: show(c.to) })}
                    </li>
                  ))}
                </ul>
              </div>
            }
            onConfirm={async () => {
              if (invalid) throw new Error(t("appVersions.invalid"));
              const body = await api<ClientUpdatePolicyView>("/admin/client/update-policy", {
                method: "PUT",
                body: JSON.stringify({ platforms: Object.fromEntries(changes.map((c) => [c.platform, c.to])) }),
              });
              setView(body);
              setDrafts(draftsFrom(body));
              setSaved(true);
            }}
          >
            {t("appVersions.save")}
          </ConfirmDialog>
          {invalid ? <span className="text-[12.5px] text-bad-text" role="status">{t("appVersions.invalid")}</span> : null}
          {!invalid && changes.length === 0 && !saved ? <span className="text-[12.5px] text-muted">{t("appVersions.noChanges")}</span> : null}
          {saved ? (
            <span className="text-[12.5px] text-muted" role="status" data-testid="app-versions-saved">
              {t("appVersions.saved", { seconds: view.cache_seconds })}
            </span>
          ) : null}
        </div>
      ) : null}
    </Card>
  );
}
