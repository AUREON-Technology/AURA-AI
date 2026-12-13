// How the console shows a date or a moment from the gateway (ADM-4).
//
// The gateway sends UTC ISO strings. Pages used to cut the first ten characters, which is the UTC
// date: an event at 23:30 in Cairo showed as the next day, with nothing saying which zone it was in.
// These format in the browser's own time zone and name it ("Nov 23, 2026, GMT+2"), so a date always
// says how to read it. Arabic keeps Western digits (owner decision 7). What is sent to the gateway is
// unchanged: still UTC ISO strings.

import type { Lang } from "./i18n";

const DAY: Intl.DateTimeFormatOptions = { year: "numeric", month: "short", day: "numeric", timeZoneName: "short" };
const MOMENT: Intl.DateTimeFormatOptions = { ...DAY, hour: "2-digit", minute: "2-digit" };

function locale(lang: Lang): string {
  return lang === "ar" ? "ar-EG-u-nu-latn" : "en";
}

function format(iso: string | null | undefined, lang: Lang, options: Intl.DateTimeFormatOptions, timeZone?: string) {
  if (!iso) {
    return "—";
  }
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) {
    // Never invent a date: show what the gateway sent.
    return iso;
  }
  return new Intl.DateTimeFormat(locale(lang), { ...options, timeZone }).format(date);
}

/** The calendar day of `iso` in the viewer's time zone, with that zone: "Nov 23, 2026, GMT+2". */
export function formatDay(iso: string | null | undefined, lang: Lang, timeZone?: string): string {
  return format(iso, lang, DAY, timeZone);
}

/** Day and time of `iso` in the viewer's time zone, with that zone: "Nov 23, 2026, 11:30 PM GMT+2". */
export function formatMoment(iso: string | null | undefined, lang: Lang, timeZone?: string): string {
  return format(iso, lang, MOMENT, timeZone);
}

/**
 * The time zone a `datetime-local` input is read in (the browser's own), for its label: its IANA
 * name and its short name at `at` (which can differ in summer), e.g. "Africa/Cairo, GMT+2".
 */
export function localZoneLabel(lang: Lang, at: Date = new Date(), timeZone?: string): string {
  const resolved = new Intl.DateTimeFormat(locale(lang), { timeZone }).resolvedOptions().timeZone;
  const short = new Intl.DateTimeFormat(locale(lang), { timeZone, timeZoneName: "short" })
    .formatToParts(at)
    .find((part) => part.type === "timeZoneName")?.value;
  return short && short !== resolved ? `${resolved}, ${short}` : resolved;
}
