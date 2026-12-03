import { expect, test } from "@playwright/test";

const app = process.env.PLAYWRIGHT_BASE_URL || "http://127.0.0.1:3000";

// Link previews: WhatsApp, Telegram, Slack and friends fetch the page with no session and read
// the raw HTML. Without Open Graph tags the card shows a bare hostname and looks like spam. An
// unauthenticated console URL lands on /login, which carries the root layout's metadata.

function metaContent(html: string, attr: "property" | "name", key: string): string | undefined {
  const tag = new RegExp(`<meta[^>]*${attr}="${key}"[^>]*>`).exec(html)?.[0];
  return tag && /content="([^"]*)"/.exec(tag)?.[1];
}

test("the console serves an Open Graph card with an absolute, fetchable image", async () => {
  const response = await fetch(`${app}/login`);
  expect(response.status).toBe(200);
  const html = await response.text();

  expect(metaContent(html, "property", "og:title")).toBe("AURA Console");
  expect(metaContent(html, "property", "og:description")).toContain("AURA AI gateway");
  expect(metaContent(html, "property", "og:type")).toBe("website");
  expect(metaContent(html, "name", "twitter:card")).toBe("summary_large_image");

  // Crawlers do not resolve relative urls: the image must be absolute.
  const image = metaContent(html, "property", "og:image");
  expect(image, "og:image").toMatch(/^https?:\/\/.+\/og\.png$/);
  expect(metaContent(html, "property", "og:image:width")).toBe("1200");
  expect(metaContent(html, "property", "og:image:height")).toBe("630");
  expect(metaContent(html, "name", "twitter:image")).toBe(image);

  // The image is served without a session (the middleware skips files), as a PNG small enough
  // for WhatsApp's large preview (it drops images over roughly 300 KB).
  const file = await fetch(`${app}/og.png`);
  expect(file.status).toBe(200);
  expect(file.headers.get("content-type")).toBe("image/png");
  expect((await file.arrayBuffer()).byteLength).toBeLessThan(300 * 1024);

  // A real favicon, not the browser's default blank tab.
  expect(html).toMatch(/<link[^>]*rel="icon"[^>]*href="[^"]*favicon\.svg"/);
  expect((await fetch(`${app}/favicon.svg`)).status).toBe(200);
});
