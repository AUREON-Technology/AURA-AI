"use client";

import { useEffect, useState } from "react";

import { ThumbsDown, ThumbsUp } from "lucide-react";

import { Alert } from "@/components/ui/alert";
import { Card, CardHeader, CardTitle } from "@/components/ui/card";
import { Metric, MetricGrid } from "@/components/ui/metric";
import { PageHeader } from "@/components/ui/page-header";
import { useI18n } from "@/lib/i18n/context";
import { api } from "@/lib/api";

type Ratings = { days: number; good: number; bad: number; total: number };

const DAYS = 30;

/**
 * How answers were rated, in numbers. The page used to turn rated chats into a training file; it no
 * longer reads a chat at all (docs/plans/own-egyptian-model_plan.md).
 */
export default function LearningPage() {
  const { t, errorText } = useI18n();
  const [ratings, setRatings] = useState<Ratings | null>(null);
  const [error, setError] = useState<unknown>(null);

  useEffect(() => {
    api<Ratings>(`/admin/learning/ratings?days=${DAYS}`)
      .then(setRatings)
      .catch((err: unknown) => setError(err));
  }, []);

  const loading = !ratings && !error;

  return (
    <>
      <PageHeader title={t("nav.learning")}>{t("learning.sub")}</PageHeader>
      {error ? <Alert>{errorText(error)}</Alert> : null}

      <Card>
        <CardHeader>
          <CardTitle>{t("learning.ratings", { days: DAYS })}</CardTitle>
        </CardHeader>
        <MetricGrid>
          <Metric index={0} icon={ThumbsUp} label={t("learning.good")} loading={loading} value={ratings?.good ?? "—"} />
          <Metric index={1} icon={ThumbsDown} label={t("learning.bad")} loading={loading} value={ratings?.bad ?? "—"} />
        </MetricGrid>
        <p className="mt-3 text-[13px] text-muted">{t("learning.scale")}</p>
      </Card>
    </>
  );
}
