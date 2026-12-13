import { expect, test } from "@playwright/test";

import { formatDay, formatMoment, localZoneLabel } from "../../src/lib/dates";

// ADM-4: dates were the first ten characters of a UTC string, so a payment at 23:30 in Cairo
// showed as the next day with no zone named. They are now formatted in the viewer's zone (passed
// explicitly here, so the test reads the same on any machine) and say which zone that is.

const LATE = "2026-11-23T22:30:00+00:00";

test("a day is the viewer's calendar day, with the zone", () => {
  expect(formatDay(LATE, "en", "UTC")).toBe("Nov 23, 2026, UTC");
  // 00:30 the next day in Cairo: the UTC cut showed the 23rd.
  expect(formatDay(LATE, "en", "Africa/Cairo")).toBe("Nov 24, 2026, GMT+2");
});

test("a moment carries its time and zone", () => {
  expect(formatMoment(LATE, "en", "UTC")).toBe("Nov 23, 2026, 10:30 PM UTC");
  expect(formatMoment(LATE, "en", "Africa/Cairo")).toBe("Nov 24, 2026, 12:30 AM GMT+2");
});

test("Arabic keeps Western digits (owner decision 7)", () => {
  const text = formatMoment(LATE, "ar", "Africa/Cairo");
  expect(text).toContain("2026");
  expect(text).toContain("12:30");
  expect(text).not.toMatch(/[٠-٩]/);
});

test("nothing to show is a dash; an unreadable value is shown as sent", () => {
  expect(formatDay(null, "en")).toBe("—");
  expect(formatDay(undefined, "en")).toBe("—");
  expect(formatMoment("", "en")).toBe("—");
  expect(formatMoment("not a date", "en")).toBe("not a date");
});

test("the zone label names the zone and its short name at that moment", () => {
  expect(localZoneLabel("en", new Date("2030-01-10T08:00:00Z"), "Africa/Cairo")).toBe("Africa/Cairo, GMT+2");
  expect(localZoneLabel("en", new Date("2030-01-10T08:00:00Z"), "UTC")).toBe("UTC");
});
