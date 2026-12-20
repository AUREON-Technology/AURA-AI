"use client";

import { useEffect, useState } from "react";

import { PlanToolCapsPanel } from "@/components/tools/plan-tool-caps";
import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { PageHeader } from "@/components/ui/page-header";
import { Table, TableBody, TableCell, TableEmpty, TableHead, TableHeader, TableRow, TableSkeleton } from "@/components/ui/table";
import { api } from "@/lib/api";
import { useI18n } from "@/lib/i18n/context";
import type { AdminStatus, ToolGroup, ToolRow } from "@/lib/types";

/** When the person is asked before the tool runs (mirrors GET /tools `approval`, ADR-006). */
function approvalOf(tool: ToolRow): "always" | "untrusted" | "never" {
  if (tool.requires_confirmation) return "always";
  return tool.side_effecting ? "untrusted" : "never";
}

export default function ToolsPage() {
  const { t, errorText } = useI18n();
  const [tools, setTools] = useState<ToolRow[]>([]);
  const [groups, setGroups] = useState<ToolGroup[]>([]);
  const [error, setError] = useState<unknown>(null);
  const [loaded, setLoaded] = useState(false);

  useEffect(() => {
    api<AdminStatus>("/admin/status")
      .then((status) => {
        setTools(status.tools ?? []);
        setGroups(status.tool_groups ?? []);
      })
      .catch((err: unknown) => setError(err))
      .finally(() => setLoaded(true));
  }, []);

  return (
    <>
      <PageHeader title={t("nav.tools")}>{t("tools.sub")}</PageHeader>
      {error ? <Alert>{errorText(error)}</Alert> : null}

      {groups.length > 0 ? (
        <section className="mb-8" aria-labelledby="tool-groups-title">
          <h2 id="tool-groups-title" className="text-[15px] font-semibold">{t("tools.groups")}</h2>
          <p className="mb-3 text-[13px] text-muted">{t("tools.groupsSub")}</p>
          <ul className="grid gap-2" data-testid="tool-groups">
            {groups.map((group) => (
              <li key={group.condition} className="rounded-lg border border-line p-3 text-[13px]">
                <div className="flex flex-wrap items-center gap-2">
                  <Badge tone={group.enabled ? "ok" : "warn"}>
                    {group.enabled ? t("tools.groupOn") : t("tools.groupOff")}
                  </Badge>
                  <code className="text-xs">{group.condition}</code>
                </div>
                <p className="mt-1 text-muted">
                  {[...group.registered, ...group.unregistered.map((name) => `${name} (off)`)].join(", ")}
                </p>
              </li>
            ))}
          </ul>
        </section>
      ) : null}

      <Table>
        <TableHeader>
          <TableRow>
            <TableHead>{t("tools.colTool")}</TableHead>
            <TableHead>{t("tools.colKind")}</TableHead>
            <TableHead>{t("tools.colApproval")}</TableHead>
            <TableHead>{t("tools.colSensitivity")}</TableHead>
            <TableHead>{t("tools.colCapability")}</TableHead>
            <TableHead>{t("tools.colTimeout")}</TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {!loaded ? <TableSkeleton cols={6} /> : null}
          {loaded && tools.length === 0 ? <TableEmpty colSpan={6}>{t("tools.empty")}</TableEmpty> : null}
          {tools.map((tool) => {
            const approval = approvalOf(tool);
            return (
              <TableRow key={tool.name} data-testid={`tool-${tool.name}`}>
                <TableCell>
                  <div className="font-medium">{tool.name}</div>
                  {tool.description ? <div className="max-w-md text-xs text-muted">{tool.description}</div> : null}
                </TableCell>
                <TableCell>
                  <Badge tone={tool.side_effecting ? "warn" : "neutral"}>
                    {tool.side_effecting ? t("tools.kindWrite") : t("tools.kindRead")}
                  </Badge>
                </TableCell>
                <TableCell>
                  {approval === "always" ? t("tools.approvalAlways")
                    : approval === "untrusted" ? t("tools.approvalUntrusted")
                    : t("tools.approvalNever")}
                </TableCell>
                <TableCell>{tool.sensitivity ?? "—"}</TableCell>
                <TableCell>{tool.required_capability ? <code className="text-xs">{tool.required_capability}</code> : "—"}</TableCell>
                <TableCell>{tool.timeout_s != null ? `${tool.timeout_s}s` : "—"}</TableCell>
              </TableRow>
            );
          })}
        </TableBody>
      </Table>
      <p className="mt-4 text-[13px] text-muted">{t("tools.policyNote")}</p>
      <PlanToolCapsPanel />
    </>
  );
}
