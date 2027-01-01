import { expect, test } from "@playwright/test";

import { clockTime, draftFrom, ruleFrom, runMoment, weekdayName, type CareDraft } from "../../src/lib/care-schedule";

// The schedule editor's four choices become the gateway's one rule and back (ADR-093).

const base: CareDraft = draftFrom({ interval_minutes: null, times: ["00:30"], weekdays: [0, 1, 2, 3, 4, 5, 6] });

test("a stored schedule opens on the choice that made it", () => {
  const kind = (interval_minutes: number | null, times: string[] = [], weekdays: number[] = []) => {
    const draft = draftFrom({ interval_minutes, times, weekdays });
    return [draft.kind, draft.customMode, draft.every, draft.unit];
  };
  expect(base.kind).toBe("day");
  expect(kind(60)[0]).toBe("hour");
  expect(kind(null, ["09:00"], [6])[0]).toBe("week");
  expect(kind(null, ["09:00", "18:00"], [6]).slice(0, 2)).toEqual(["custom", "days"]);
  expect(kind(180)).toEqual(["custom", "every", "3", "hours"]);
  expect(kind(3 * 1440)).toEqual(["custom", "every", "3", "days"]);
});

test("every stored schedule is saved again as it was", () => {
  for (const rule of [
    { interval_minutes: 60, times: [], weekdays: [] },
    { interval_minutes: 300, times: [], weekdays: [] },
    { interval_minutes: 1440, times: [], weekdays: [] },
    { interval_minutes: null, times: ["00:30", "12:00"], weekdays: [0, 1, 2, 3, 4, 5, 6] },
    { interval_minutes: null, times: ["09:00"], weekdays: [6] },
    { interval_minutes: null, times: ["09:00", "18:00"], weekdays: [1, 6] },
  ]) {
    expect(ruleFrom(draftFrom(rule))).toEqual(rule);
  }
});

test("what is not a schedule yet cannot be saved", () => {
  expect(ruleFrom({ ...base, times: [""] })).toBeNull();
  expect(ruleFrom({ ...base, kind: "week", weekTime: "" })).toBeNull();
  expect(ruleFrom({ ...base, kind: "custom", customMode: "days", weekdays: [] })).toBeNull();
  for (const every of ["", "0", "-1", "1.5", "x", "367"]) {
    expect(ruleFrom({ ...base, kind: "custom", customMode: "every", every, unit: "days" })).toBeNull();
  }
});

test("the same time twice is one time, and times are in order", () => {
  expect(ruleFrom({ ...base, times: ["18:00", "09:00", "18:00"] })?.times).toEqual(["09:00", "18:00"]);
});

test("names and times are in the reader's language, and a run is shown where the schedule is", () => {
  expect([weekdayName(0, "en"), weekdayName(6, "en", "short"), weekdayName(4, "ar")]).toEqual(["Monday", "Sun", "الجمعة"]);
  expect(clockTime("00:30", "en")).toMatch(/^12:30\sAM$/);
  expect(runMoment("2027-01-02T22:30:00+00:00", "en", "Africa/Cairo")).toMatch(/^Sun, Jan 3, 12:30\sAM$/);
});
