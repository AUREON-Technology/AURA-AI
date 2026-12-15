"use client";

import { Monitor, Moon, Sun } from "lucide-react";
import { useSyncExternalStore } from "react";

import { Button } from "@/components/ui/button";
import { useI18n } from "@/lib/i18n/context";
import { THEME_COOKIE, nextTheme, parseTheme, type ThemeChoice } from "@/lib/theme";

const ONE_YEAR_S = 60 * 60 * 24 * 365;

const CHANGED = "aura-theme-changed";

// The attribute on <html> is the store: the server snapshot is "system", and React re-reads the
// real one right after hydration, so a chosen theme never causes a hydration mismatch.
function subscribe(onChange: () => void) {
  window.addEventListener(CHANGED, onChange);
  return () => window.removeEventListener(CHANGED, onChange);
}
const snapshot = (): ThemeChoice => parseTheme(document.documentElement.dataset.theme);
const serverSnapshot = (): ThemeChoice => "system";

/**
 * Light, dark or the device's own setting (UX-17). The colours are the generated token blocks in
 * globals.css; this only sets `data-theme` and remembers it in a cookie. No reload: unlike the
 * language, nothing rendered on the server depends on it beyond that one attribute.
 */
export function ThemeToggle() {
  const { t } = useI18n();
  const choice = useSyncExternalStore(subscribe, snapshot, serverSnapshot);
  const label = t(choice === "system" ? "theme.system" : choice === "light" ? "theme.light" : "theme.dark");
  const Icon = choice === "system" ? Monitor : choice === "light" ? Sun : Moon;
  return (
    <Button
      variant="outline"
      size="sm"
      className="min-w-9 px-2.5"
      aria-label={label}
      title={label}
      data-testid="theme-toggle"
      data-theme-choice={choice}
      onClick={() => {
        const next = nextTheme(choice);
        if (next === "system") {
          delete document.documentElement.dataset.theme;
          document.cookie = `${THEME_COOKIE}=; path=/; max-age=0; samesite=lax`;
        } else {
          document.documentElement.dataset.theme = next;
          document.cookie = `${THEME_COOKIE}=${next}; path=/; max-age=${ONE_YEAR_S}; samesite=lax`;
        }
        window.dispatchEvent(new Event(CHANGED));
      }}
    >
      <Icon aria-hidden="true" className="size-[15px]" />
    </Button>
  );
}
