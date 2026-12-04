// Where a dashboard card points. Embedding needs the /grafana route nginx provides on the VPS;
// elsewhere the stack's own URL is needed. With neither there is nowhere to go, and no card.
export function grafanaHref(uid: string, env: { embed?: string; base?: string }): string | null {
  const base = env.base || (env.embed === "1" ? "/grafana" : "");
  return base ? `${base.replace(/\/+$/, "")}/d/${uid}?orgId=1&kiosk` : null;
}
