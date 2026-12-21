# App updates

## Minimum app build

Added 2026-12-21. The server can tell an installed app (Android, iOS, Windows, Linux, macOS) that it
is too old and must update before it is served. The owner sets the lowest build each platform may
use; nothing is blocked until a minimum is set.

**Built and tested locally (pytest, console lint/typecheck/build). Not live** until the change that
adds it is merged and deployed, and migration `0065` has run.

### What the app sends

Every request from an installed app may carry two headers:

| Header | Value |
| --- | --- |
| `X-AURA-Client-Platform` | `android`, `windows`, `linux`, `macos`, `ios` or `web` (case-insensitive) |
| `X-AURA-Client-Build` | the app's build number, a whole number from 1 to 2147483647 |

### Public policy endpoint

`GET /api/v3/client/update-policy` needs no sign-in and is answered with `Cache-Control: no-store`:

```json
{"platforms": {"android": {"min_build": 120}, "windows": {"min_build": null},
               "linux": {"min_build": null}, "macos": {"min_build": null}, "ios": {"min_build": 45}}}
```

`null` means no minimum. The web app is not listed: it always runs the build the server serves.

### 426 Upgrade Required

When both headers are present and valid, the platform has a minimum and the build is below it, the
gateway answers before any route runs (`aura_core/api/client_updates.py`, `ClientVersionMiddleware`):

```http
HTTP/1.1 426 Upgrade Required
Content-Type: application/json
Cache-Control: no-store

{"error": "client_update_required",
 "message": "this app (android build 119) is too old; update to build 120 or later",
 "retryable": false,
 "details": {"platform": "android", "build": 119, "min_build": 120},
 "platform": "android",
 "min_build": 120}
```

It is the gateway's usual error envelope (`error`, `message`, `retryable`, `details`), with
`platform` and `min_build` also at the top level. Never blocked:

- a request without both headers, or with a value that does not parse (unknown platform, not a whole
  number, 0 or less, too large);
- `web`;
- the policy endpoint itself, `/health/*`, `/metrics`, and the sign-in routes under `/api/v3/auth/`,
  so an old app can always read the policy and reach its update screen;
- WebSocket connections (the check looks at HTTP requests only);
- any request while the policy cannot be read (the check fails open and logs a warning).

### Where the figure comes from

1. The console: **Platform > App versions** (`/platform/app-versions`, Super Admin only). One box per
   platform; empty means no minimum. Save asks for the word `update` and lists the changes.
   Stored in `aura_client_min_builds` (migration `0065`), audited as `client.min_build`.
2. Otherwise `AURA_CLIENT_MIN_BUILD_<PLATFORM>` (e.g. `AURA_CLIENT_MIN_BUILD_ANDROID=120`) on the
   gateway. Unset or `0` means no minimum. The console's figure wins when both are set; clearing the
   console's box falls back to the variable.

Each gateway worker keeps the figures for 30 seconds, so a change reaches every worker within that
time (the worker that took the change applies it at once).

### Admin API

Super Admin only, like the plan limits routes:

- `GET /api/v3/admin/client/update-policy`
- `PUT /api/v3/admin/client/update-policy` with `{"platforms": {"android": 120, "ios": null}}`.
  Only the platforms named change; `null` (or `0`) removes the console's figure. An unknown platform
  (including `web`), a negative or too-large number, an empty object or any other field is a 422.

Both answer:

```json
{"cache_seconds": 30,
 "platforms": [{"platform": "android", "min_build": 120, "source": "console",
                "console_min_build": 120, "environment_min_build": null,
                "updated_at": "2026-12-21T09:00:00+00:00", "updated_by": "owner@example.com"}, ...]}
```

`source` is `console`, `environment` or `none`. Platforms always come in the order android, windows,
linux, macos, ios.
