"use client";

import { useEffect, useState } from "react";

import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Card, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { api } from "@/lib/api";
import { formatDay, formatMoment } from "@/lib/dates";
import { useI18n } from "@/lib/i18n/context";
import type { CareMap } from "@/lib/types";

// Every module and part of AURA (aura_core/care/parts.py), with the files the runner last saw for each.
// Nothing has been checked for improvements yet: that starts with Upgrade & Improve.

export default function CareMapPage() {
  const { t, lang, errorText } = useI18n();
  const [map, setMap] = useState<CareMap | null>(null);
  const [error, setError] = useState<unknown>(null);

  useEffect(() => {
    let live = true;
    api<CareMap>("/admin/care/map")
      .then((body) => { if (live) setMap(body); })
      .catch((err: unknown) => { if (live) setError(err); });
    return () => { live = false; };
  }, []);

  if (error) return <Alert>{errorText(error)}</Alert>;
  if (!map) return <Skeleton className="h-40 w-full" />;
  const parts = map.modules.reduce((sum, m) => sum + m.parts.length, 0);
  return (
    <div className="flex flex-col gap-4">
      <p className="text-[13.5px] text-muted" data-testid="care-map-line">
        {t("care.mapLine", { modules: map.modules.length, parts })}{" "}
        {map.read_at ? t("care.mapRead", { when: formatMoment(map.read_at, lang) }) : t("care.mapNotRead")}
      </p>
      <div className="grid gap-4 desk:grid-cols-2">
        {map.modules.map((m) => (
          <Card key={m.key} className="p-4" data-testid="care-module">
            <CardTitle>{m.name[lang]}</CardTitle>
            <ul className="mt-3 flex flex-col divide-y divide-line text-[13.5px]">
              {m.parts.map((p) => (
                <li key={p.key} className="flex flex-wrap items-center justify-between gap-2 py-1.5">
                  <span>{p.name[lang]}</span>
                  <span className="flex flex-wrap items-center gap-2 text-[12.5px] text-muted">
                    {p.open_faults > 0 ? <Badge tone="warn">{t("care.partFaults", { count: p.open_faults })}</Badge> : null}
                    {p.files !== null ? t("care.partFiles", { count: p.files }) : null}
                    {p.changed_at ? <span>{t("care.partChanged", { when: formatDay(p.changed_at, lang) })}</span> : null}
                    <Badge>{t("care.notChecked")}</Badge>
                  </span>
                </li>
              ))}
            </ul>
          </Card>
        ))}
      </div>
      {map.unplaced_count > 0 ? (
        <Card data-testid="care-unplaced">
          <CardHeader className="mb-2">
            <div>
              <CardTitle>{t("care.unplaced", { count: map.unplaced_count })}</CardTitle>
              <CardDescription>{t("care.unplacedSub")}</CardDescription>
            </div>
          </CardHeader>
          <ul className="text-xs text-muted" dir="ltr">
            {map.unplaced.map((path) => <li key={path} className="[overflow-wrap:anywhere]"><code>{path}</code></li>)}
          </ul>
        </Card>
      ) : null}
    </div>
  );
}
