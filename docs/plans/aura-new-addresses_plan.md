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
4. `console.aureon-ai.tech` goes to AUREON's own console, a separate service, once AURA's has moved.
5. AURA's texts say **AUREON Technologies** (was AUREON Technology).

## Stages

1. **Old and new side by side.** Merged (#701). Both names work, nothing uses a new one by default.
2. The company site and its console, in a repository of their own.
3. **The new names go live**: DNS, Railway, sign-in settings. Owner's yes needed.
4. **The new names become the main ones** (this change). Merge only after stage 3. The switches it brings are off.
5. The company site opens at `aureon-ai.tech`, and `console.aureon-ai.tech` changes hands.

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

## Stage 4, built

| What | Where |
|---|---|
| New builds use `aura-api` and link to `aura` | `BackendUrlSettings.productionUrl`, `LegalLinks`, `scripts/build-web-app.sh`, `scripts/deploy_app.ps1`, the publishing workflows |
| **No build is made for a name that is not live.** Every publishing workflow first checks that the server and the site answer and that the server allows the site. Merged too early, it stops there and what is live stays | `scripts/check-live-addresses.sh` |
| A notice above every screen of the web app at `web.aureon-ai.tech`, and only there | `MovedAddressNotice` |
| `web.aureon-ai.tech` forwards the pages people open, with their query, by a 302. Files stay, for open tabs and old copies of the setup file. **Off** until `AURA_FORWARD_TO` is set on `AURA-Web` | `aura_web/nginx/default.conf.template` |
| `/` on `aura.aureon-ai.tech` opens AURA's page on the company site. **Off** (it opens the app) until `AURA_PAGE_URL` is set on `AURA-Web` | same file |
| `console.aureon-ai.tech` ends the operator's session, deletes its cookies and forwards to the same page. **Off** until `AURA_CONSOLE_FORWARD_TO` is set on `AURA-Admin` | `aura_admin/src/lib/moved-console.ts` |
| The name AUREON Technologies in AURA's answers, the plans page and the policies, with a new "last updated" date | `identity.py`, `aura_web/site/` |

Not changed on purpose: the Android signing name (`O=AUREON Technology`), because a signing identity cannot change, and
the GitHub organization's name.

## The live changes, in order

Each step is the owner's own yes. "Undo" puts back what was there; nothing is deleted.

### Stage 3: the new names go live

| # | Change | Who | Test | Undo |
|---|---|---|---|---|
| 1 | Railway: add `aura.aureon-ai.tech` to `AURA-Web`, `aura-api` to `AURA-AI`, `aura-console` to `AURA-Admin` | assistant | Railway shows the DNS records to add | Remove the names |
| 2 | Hostinger DNS: the CNAME and TXT records Railway shows, three names | assistant | Each name has a certificate; `/healthz` or `/health/live` answers 200 | Remove the records |
| 3 | Railway, `AURA-AI`: `ALLOWED_ORIGINS` = the current list plus `https://aura.aureon-ai.tech`. **Restarts the server** | assistant | The web app at `aura.../web/` loads data | Set the old list |
| 4 | Firebase, Authentication, Settings, Authorized domains: add `aura.aureon-ai.tech` | owner | Sign in with Google and with email there | Remove it |
| 5 | Google Cloud, the operator console's OAuth client: origin `https://aura-console.aureon-ai.tech`, redirect `https://aura-console.aureon-ai.tech/step-up/callback` | owner | Sign in to the console there, and pass one step-up | Remove both |
| 6 | GitHub App: second callback `https://aura-api.aureon-ai.tech/api/v3/integrations/github/callback` | owner | Used in stage 4 | Remove it |

### Stage 4: the new names become the main ones

| # | Change | Who | Test | Undo |
|---|---|---|---|---|
| 1 | Merge this pull request. **Restarts the server.** The website is published again with the notice | owner | The three publishing workflows are green; `web.aureon-ai.tech/app/` shows the notice | Revert it |
| 2 | Railway, `AURA-AI`: `AURA_APP_BASE_URL=https://aura.aureon-ai.tech/web`, `AURA_CONTROL_PUBLIC_API_URL=https://aura-api.aureon-ai.tech`, `AURA_GITHUB_OAUTH_CALLBACK_URL=https://aura-api.aureon-ai.tech/api/v3/integrations/github/callback`. **One restart** | assistant | An invite link; connect GitHub | Set the old values |
| 3 | GitHub repository variable `APP_BASE_URL=https://aura.aureon-ai.tech/web` | owner | The next build's browser sign-in opens the new address | Set the old value |
| 4 | New Windows and phone builds (`scripts/deploy_app.ps1`) | owner | Chat, sign in through the browser, control a paired computer without pairing again; an old build still works | The older release |
| 5 | A few days later, Railway, `AURA-Web`: `AURA_FORWARD_TO=https://aura.aureon-ai.tech` | assistant | Old bookmark, invite link, desktop sign-in, old copy of the setup file | Empty it: works at once |
| 6 | Railway, `AURA-Admin`: `AURA_CONSOLE_FORWARD_TO=https://aura-console.aureon-ai.tech` | assistant | The old address signs out and lands on the same page of the new one | Empty it |
| 7 | Google's sign-in screen: home page and privacy links | owner | The links open | Set the old ones |

### Stage 5: the company site opens

| # | Change | Who | Test | Undo |
|---|---|---|---|---|
| 1 | At least a week after stage 4 step 6, move `console.aureon-ai.tech` from `AURA-Admin` to the company site | assistant | An old AURA bookmark lands on `aura-console`; AUREON's sign-in works | Move it back |
| 2 | `aureon-ai.tech` and `www` to the company site | assistant | Every link, both languages | Remove them: the bare domain is empty today |
| 3 | Railway, `AURA-Web`: `AURA_PAGE_URL=https://aureon-ai.tech/projects/aura` | assistant | `aura.aureon-ai.tech` opens AURA's page | Empty it |
| 4 | Railway, `AURA-AI`: take `https://aureon-ai.tech` out of `ALLOWED_ORIGINS`. The company site never calls AURA's server. **Restarts the server** | assistant | AURA works at `aura.../web/` | Put it back |
| 5 | Company console: AURA's links to the new addresses | owner or assistant | Open each one | History, bring back |

## Know before switching

* A browser keeps its data per address. People who open the app at `aura.aureon-ai.tech` sign in once more there, and their chats sync again.
* An installed web app stays on the address it was installed from. Once that address forwards, it opens the new one in a
  browser view: install it again from there.
* Files are never forwarded, so `AURA-Web` keeps serving `web.aureon-ai.tech` for good.
* `/web/` needs `/app/` on the same host: its files and its database worker are there.
