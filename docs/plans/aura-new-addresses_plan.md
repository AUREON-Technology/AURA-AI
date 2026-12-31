# AURA's new addresses

Owner request 2026-12-31: AURA moves to `aura.aureon-ai.tech/web`, `aura-api.aureon-ai.tech` and `aura-console.aureon-ai.tech`, so that `aureon-ai.tech` can become the company's own site.

| | Today | New |
|---|---|---|
| Web app | `web.aureon-ai.tech/app/` | `aura.aureon-ai.tech/web/` |
| API | `api.aureon-ai.tech` | `aura-api.aureon-ai.tech` |
| Operator console | `console.aureon-ai.tech` | `aura-console.aureon-ai.tech` |

## Owner's decisions (do not re-ask), 2026-12-31

1. The three new addresses above.
2. Code is built as draft pull requests. Merging, DNS, live settings and switching addresses each wait for the owner's own yes.
3. `api.aureon-ai.tech` stays alive: installed apps have it built in.

## Stages

1. **Old and new side by side (this change).** The code accepts both names. Nothing uses a new one by default, and the old ones behave as before.
2. The company site and its console. In a repository of their own.
3. Settings and DNS for the new names (below). Owner's yes needed.
4. Switch the defaults to the new names, with new app builds.
5. The old web addresses forward to the new ones, and `/` on `aura.aureon-ai.tech` goes to AURA's page on the company site.

## Stage 1, built

| What | Where |
|---|---|
| The one Flutter build answers at `/app/` and `/web/` on any host. The second path has its own page (`<base href>`) and manifest (`id`); the rest are links to the same files | `aura_web/nginx/make-web-path.sh`, `aura_web/Dockerfile` |
| The same rules for both paths: headers, caching, no dotfiles, invite and desktop sign-in links | `aura_web/nginx/default.conf.template` |
| `/` goes to `/app/`, and to `/web/` on `aura.aureon-ai.tech` | `map $host $aura_front_door` in the same file |
| The pages may call the API under both names | `security-headers-app.conf`, `security-headers-plans.conf` |
| The app may be pointed at both names, and knows they are one server: a computer paired under one is not told to pair again | `BackendUrlPolicy.productionApiHosts`, `sameBackendServer` |
| Both paths share one database worker, so a tab on each never writes past the other | `driftWorkerAddress` |
| The browser check covers both paths | `scripts/web-app-smoke.js` |

Read and left alone, because nothing in them refuses the new names:

* **Backend.** Allowed web origins are a setting. The guard that keeps tools away from AURA's own hosts covers every name under `aureon-ai.tech`.
* **Operator console.** The old name is only in comments and as the default of `NEXT_PUBLIC_SITE_URL` (page metadata). Sign-in uses the address it was opened at.
* **`aura_hostd`.** It keeps the address it was paired with and compares no hosts.
* **Publishing workflows.** They check `/app/` only, which stays.

## Stage 3, the settings

| Where | What |
|---|---|
| DNS and Railway custom domains | `aura` on `AURA-Web`, `aura-api` on `AURA-AI`, `aura-console` on `AURA-Admin` |
| Railway, `AURA-AI` | add `https://aura.aureon-ai.tech` to `ALLOWED_ORIGINS` (keep the others; it restarts the API) |
| Firebase, authorized domains | add `aura.aureon-ai.tech` |
| Google sign-in client of the operator console | add origin `https://aura-console.aureon-ai.tech` and redirect `https://aura-console.aureon-ai.tech/step-up/callback` |
| GitHub App | add the callback `https://aura-api.aureon-ai.tech/api/v3/integrations/github/callback` |

With stage 4, not before: `AURA_APP_BASE_URL`, `AURA_CONTROL_PUBLIC_API_URL`, `AURA_GITHUB_OAUTH_CALLBACK_URL`, `NEXT_PUBLIC_SITE_URL`, the workflows' `BACKEND_URL` and `APP_BASE_URL`, and the app's own links to the plans, policies and installer pages.

## Know before switching

* A browser keeps its data per address. People who open the app at `aura.aureon-ai.tech` sign in once more there, and their chats sync again.
* An installed web app stays on the address it was installed from.
* `/web/` needs `/app/` on the same host: its files and its database worker are there.
