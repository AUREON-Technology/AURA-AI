"use client";

import { Skeleton } from "@/components/ui/skeleton";
import { useI18n } from "@/lib/i18n/context";

/**
 * Shown while a console route's server part is still on its way (UX-17), in the shape every page
 * shares: a heading, a line under it, then content. The pages fetch their own data afterwards and
 * show their own skeletons, so this only covers the gap before the page mounts.
 */
export default function ConsoleLoading() {
  const { t } = useI18n();
  return (
    <div data-testid="route-loading" role="status" aria-busy="true" aria-label={t("common.loading")} className="flex flex-col gap-3 pt-1">
      <Skeleton className="h-6 w-48" />
      <Skeleton className="h-4 w-80 max-w-full" />
      <Skeleton className="mt-3 h-40 w-full" />
    </div>
  );
}
