import type { NextConfig } from "next";

import { MOVED_PAGES } from "./src/lib/redirects";
import { API_CONTENT_SECURITY_POLICY, staticSecurityHeaders } from "./src/lib/security-headers";

// Empty on Railway, where the console has its own host (aura-console.aureon-ai.tech) and serves from
// the root. The VPS compose files pass "/console", because there nginx shares one host between
// the console, the gateway and Grafana.
const basePath = process.env.NEXT_BASE_PATH || "";

const nextConfig: NextConfig = {
  // Required by aura_admin/Dockerfile (COPY .next/standalone). Without this,
  // `next build` does not emit standalone and the console image fails.
  output: "standalone",
  basePath,
  // Nginx is the slash policy. A Next 308 /console/ → /console plus an
  // edge 302 the other way is ERR_TOO_MANY_REDIRECTS after login.
  skipTrailingSlashRedirect: true,
  poweredByHeader: false,
  // `next dev` only: the e2e suite opens the dev server as 127.0.0.1, which Next 16 blocks by
  // default, so pages never hydrate. Has no effect on a production build.
  allowedDevOrigins: ["127.0.0.1"],
  // Keep `next dev`/`next build` from writing AGENTS.md instructions into this directory.
  agentRules: false,
  experimental: { agentUpgrade: false },
  // Security headers on every response (audit F50): on Railway nothing sits in front of the
  // console to add them. Pages get their nonce CSP from middleware.ts; see
  // src/lib/security-headers.ts. Sources here are relative to basePath.
  async headers() {
    return [
      { source: "/:path*", headers: staticSecurityHeaders(basePath) },
      {
        source: "/api/:path*",
        headers: [{ key: "Content-Security-Policy", value: API_CONTENT_SECURITY_POLICY }],
      },
    ];
  },
  // Old page addresses still open (bookmarks, links in mail and docs), with or without a base
  // path: Next puts basePath in front of every source and destination here. See
  // src/lib/redirects.ts for the map and which moves are permanent.
  // The console also used to live under /console on every host. Served from the root, old
  // bookmarks and links (/console/login, /console/providers) land on the same page without the
  // prefix, then on the page's new home. Redirects run before middleware.ts, so the session gate
  // never sees a /console path. With a base path set, /console *is* the console, so there is
  // nothing to strip.
  async redirects() {
    const moved = MOVED_PAGES.map(({ from, to, permanent }) => ({ source: from, destination: to, permanent }));
    if (basePath) {
      return moved;
    }
    return [
      ...moved,
      { source: "/console", destination: "/", permanent: true },
      { source: "/console/:path*", destination: "/:path*", permanent: true },
    ];
  },
};

export default nextConfig;
