import { expect, test } from "@playwright/test";

import { grafanaHref } from "../../src/lib/grafana";

// Railway's console has no /grafana route: a link to it was a 404. A card exists only when there
// is somewhere to send it.

test("a Grafana link exists only when Grafana is reachable from here", () => {
  expect(grafanaHref("aura-overview", {})).toBeNull();
  expect(grafanaHref("aura-overview", { embed: "0", base: "" })).toBeNull();
  expect(grafanaHref("aura-overview", { embed: "1" })).toBe("/grafana/d/aura-overview?orgId=1&kiosk");
  expect(grafanaHref("aura-overview", { base: "https://s.grafana.net/" })).toBe(
    "https://s.grafana.net/d/aura-overview?orgId=1&kiosk",
  );
});
