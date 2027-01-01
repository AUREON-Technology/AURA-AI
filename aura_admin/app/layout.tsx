import type { Metadata } from "next";
import localFont from "next/font/local";
import { cookies } from "next/headers";

import { I18nProvider } from "@/lib/i18n/context";
import { LANG_COOKIE, dirFor, parseLang } from "@/lib/i18n";
import { THEME_COOKIE, parseTheme } from "@/lib/theme";

import "./globals.css";

// Cairo for Arabic (plan decision 13), served from committed files: no build-time network.
// unicode-range keeps it to Arabic script, so English text renders exactly as before and an
// English page never downloads it; no preload and no size-adjusted Arial fallback for the same
// reason. It sits after Inter in `--font` (globals.css).
const cairo = localFont({
  src: [
    { path: "./fonts/cairo/Cairo-Regular.ttf", weight: "400", style: "normal" },
    { path: "./fonts/cairo/Cairo-Medium.ttf", weight: "500", style: "normal" },
    { path: "./fonts/cairo/Cairo-SemiBold.ttf", weight: "600", style: "normal" },
    { path: "./fonts/cairo/Cairo-Bold.ttf", weight: "700", style: "normal" },
  ],
  variable: "--font-cairo",
  display: "swap",
  preload: false,
  adjustFontFallback: false,
  declarations: [
    {
      prop: "unicode-range",
      value: "U+0600-06FF, U+0750-077F, U+0870-08FF, U+FB50-FDFF, U+FE70-FEFF, U+200C-200F",
    },
  ],
});

// Link preview (WhatsApp, Telegram, Slack, X, LinkedIn): crawlers read the raw HTML without a
// session, and an unauthenticated page redirects to /login, which inherits this. The image and the
// icons live in public/ and need the base path spelled out: the VPS stack serves the console under
// /console, Railway at the root. Override the origin with NEXT_PUBLIC_SITE_URL.
const basePath = process.env.NEXT_PUBLIC_BASE_PATH || process.env.NEXT_BASE_PATH || "";
const siteUrl = (process.env.NEXT_PUBLIC_SITE_URL || "https://aura-console.aureon-ai.tech").replace(/\/+$/, "");
const previewTitle = "AURA Console";
const previewDescription = "Operator console for the AURA AI gateway: providers, customers and usage.";

export const metadata: Metadata = {
  metadataBase: new URL(siteUrl),
  title: { default: previewTitle, template: "%s · AURA Console" },
  description: previewDescription,
  applicationName: "AURA Console",
  icons: {
    icon: [{ url: `${basePath}/favicon.svg`, type: "image/svg+xml" }],
    apple: [{ url: `${basePath}/apple-touch-icon.png`, sizes: "192x192", type: "image/png" }],
  },
  openGraph: {
    type: "website",
    siteName: "AURA AI",
    title: previewTitle,
    description: previewDescription,
    url: `${basePath}/`,
    images: [
      {
        url: `${basePath}/og.png`,
        width: 1200,
        height: 630,
        type: "image/png",
        alt: "AURA Console: the operator console for the AURA AI gateway",
      },
    ],
  },
  twitter: {
    card: "summary_large_image",
    title: previewTitle,
    description: previewDescription,
    images: [`${basePath}/og.png`],
  },
};

export default async function RootLayout({ children }: { children: React.ReactNode }) {
  // Read on the server so the first paint already has the right direction (no LTR flash).
  const jar = await cookies();
  const lang = parseLang(jar.get(LANG_COOKIE)?.value);
  // Same for the theme (UX-17): no attribute means follow the device, as before.
  const theme = parseTheme(jar.get(THEME_COOKIE)?.value);
  return (
    <html
      lang={lang}
      dir={dirFor(lang)}
      className={cairo.variable}
      data-theme={theme === "system" ? undefined : theme}
    >
      <body>
        <I18nProvider lang={lang}>{children}</I18nProvider>
      </body>
    </html>
  );
}
