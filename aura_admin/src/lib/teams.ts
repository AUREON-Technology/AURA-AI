// How the Companies pages show a team's state (GET /admin/teams, ADR-094).
import type { MessageKey } from "@/lib/i18n";
import type { TeamRow } from "@/lib/types";

type Tone = "ok" | "warn" | "bad";

/** The one thing worth saying about a team: too many people for its plan, a late payment, or all well. */
export function teamState(row: Pick<TeamRow, "over_seats" | "subscription">): { key: MessageKey; tone: Tone } {
  if (row.over_seats) return { key: "teams.state.overSeats", tone: "warn" };
  if (row.subscription === "grace" || row.subscription === "past_due") return { key: "teams.state.late", tone: "bad" };
  return { key: "teams.state.active", tone: "ok" };
}

/** Bytes as the console shows them: "42 MB", "5 GB". Units stay as they are in both languages. */
export function fileSize(bytes: number): string {
  const units = ["B", "KB", "MB", "GB", "TB"];
  let value = bytes;
  let unit = 0;
  while (value >= 1024 && unit < units.length - 1) {
    value /= 1024;
    unit += 1;
  }
  return `${value >= 10 || Number.isInteger(value) ? Math.round(value) : value.toFixed(1)} ${units[unit]}`;
}
