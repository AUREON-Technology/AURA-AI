/**
 * The console's theme choice (UX-17). Absent or anything else means "follow the device", which
 * is what the console did before there was a choice. The root layout reads the cookie on the
 * server and sets `<html data-theme>`, so the first paint already has the chosen colours.
 */
export const THEME_COOKIE = "aura_console_theme";

export type ThemeChoice = "system" | "light" | "dark";

export function parseTheme(value: string | undefined | null): ThemeChoice {
  return value === "light" || value === "dark" ? value : "system";
}

/** system → light → dark → system: one button walks all three. */
export function nextTheme(current: ThemeChoice): ThemeChoice {
  return current === "system" ? "light" : current === "light" ? "dark" : "system";
}
