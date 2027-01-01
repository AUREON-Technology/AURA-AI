// The schedule editor's four choices (Hour, Day, Week, Custom) and the one rule the gateway keeps:
// an interval, or times on weekdays. No React here, so the unit tests can run it.

import type { CareSchedule } from "./types";

export type CareKind = "hour" | "day" | "week" | "custom";

export type CareDraft = {
  kind: CareKind;
  /** Day and Custom. */
  times: string[];
  /** Week: the one day. 0 is Monday. */
  weekday: number;
  /** Week: the one time. */
  weekTime: string;
  /** Custom: on chosen days, or every so often. */
  customMode: "days" | "every";
  weekdays: number[];
  every: string;
  unit: "hours" | "days";
};

export type CareRule = { interval_minutes: number | null; times: string[]; weekdays: number[] };

const DAY_MINUTES = 24 * 60;
const ALL_DAYS = [0, 1, 2, 3, 4, 5, 6];
export const MAX_TIMES = 24;

export function draftFrom(schedule: Pick<CareSchedule, "interval_minutes" | "times" | "weekdays">): CareDraft {
  const { interval_minutes: interval, times, weekdays } = schedule;
  const draft: CareDraft = {
    kind: "custom",
    times: times.length ? times : ["00:30"],
    weekday: weekdays[0] ?? 0,
    weekTime: times[0] ?? "00:30",
    customMode: interval === null ? "days" : "every",
    weekdays: weekdays.length ? weekdays : [0],
    every: "3",
    unit: "days",
  };
  if (interval === 60) return { ...draft, kind: "hour" };
  if (interval !== null) {
    const days = interval % DAY_MINUTES === 0;
    return { ...draft, unit: days ? "days" : "hours", every: String(days ? interval / DAY_MINUTES : interval / 60) };
  }
  if (weekdays.length === 7) return { ...draft, kind: "day" };
  if (weekdays.length === 1 && times.length === 1) return { ...draft, kind: "week" };
  return draft;
}

/** What Save sends, or null while the draft is not a schedule yet. The gateway checks it again. */
export function ruleFrom(draft: CareDraft): CareRule | null {
  const valid = (times: string[]) => times.length > 0 && times.every((t) => /^([01]\d|2[0-3]):[0-5]\d$/.test(t));
  const unique = (times: string[]) => [...new Set(times)].sort();
  if (draft.kind === "hour") return { interval_minutes: 60, times: [], weekdays: [] };
  if (draft.kind === "day") {
    return valid(draft.times) ? { interval_minutes: null, times: unique(draft.times), weekdays: ALL_DAYS } : null;
  }
  if (draft.kind === "week") {
    return valid([draft.weekTime]) ? { interval_minutes: null, times: [draft.weekTime], weekdays: [draft.weekday] } : null;
  }
  if (draft.customMode === "every") {
    const every = /^\d{1,4}$/.test(draft.every) ? Number(draft.every) : 0;
    const minutes = every * (draft.unit === "days" ? DAY_MINUTES : 60);
    return minutes >= 60 && minutes <= 366 * DAY_MINUTES ? { interval_minutes: minutes, times: [], weekdays: [] } : null;
  }
  return valid(draft.times) && draft.weekdays.length > 0
    ? { interval_minutes: null, times: unique(draft.times), weekdays: [...draft.weekdays].sort((a, b) => a - b) }
    : null;
}

/** A weekday's name in the operator's language. 0 is Monday (2024-01-01 was one). */
export function weekdayName(day: number, lang: "en" | "ar", width: "short" | "long" = "long"): string {
  return new Intl.DateTimeFormat(lang === "ar" ? "ar-EG-u-nu-latn" : "en", { weekday: width, timeZone: "UTC" })
    .format(new Date(Date.UTC(2024, 0, 1 + day)));
}

/** "09:30" as the operator's language writes a time. */
export function clockTime(time: string, lang: "en" | "ar"): string {
  const [h, m] = time.split(":").map(Number);
  return new Intl.DateTimeFormat(lang === "ar" ? "ar-EG-u-nu-latn" : "en", { hour: "numeric", minute: "2-digit", timeZone: "UTC" })
    .format(new Date(Date.UTC(2024, 0, 1, h, m)));
}

/** A run's time where the schedule is: "Sun, Jan 3, 12:30 AM". */
export function runMoment(iso: string, lang: "en" | "ar", timeZone: string): string {
  return new Intl.DateTimeFormat(lang === "ar" ? "ar-EG-u-nu-latn" : "en", {
    weekday: "short", month: "short", day: "numeric", hour: "numeric", minute: "2-digit", timeZone,
  }).format(new Date(iso));
}
