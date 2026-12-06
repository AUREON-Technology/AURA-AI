# Connecting users' GitHub accounts (the Engineer's GitHub tools)

> **Status: built and unit-tested, not proven live.** Nothing here has been run against a real
> GitHub App or a deployed gateway. The owner checklist in section 8 is what turns "built" into
> "proven"; until someone runs it and records the result, treat every step below as unverified in
> production. Statements are checked against the code (file names given); where GitHub's own
> behaviour is relied on and could not be confirmed from its public docs it is labelled
> **Assumption**.

Each user can connect *their own* GitHub account, so the Engineer's GitHub tools act as that user,
on the repositories the GitHub App can reach. This is the per-user path in
`aura_backend/api/v2/github_integration.py`; the other path, one shared PAT (`AURA_GITHUB_TOKEN`),
is not covered here. When both are configured the per-user path wins
(`GitHubSettings`, `aura_core/config/settings.py`).

## 1. Register the GitHub App

GitHub → Settings → Developer settings → **GitHub Apps** → New. A GitHub App (not an OAuth App):
the flow stores a user-to-server token and the revoke call uses the App's client id and secret.

| Field | Value |
|---|---|
| Callback URL | exactly `AURA_GITHUB_OAUTH_CALLBACK_URL` (section 2) |
| Request user authorization (OAuth) during installation | not needed; the flow starts from AURA's own Connect button |
| Webhook | off (nothing in AURA consumes one) |
| Where can this App be installed | your choice (any account / only yours) |

Keep the **Client ID** and generate a **client secret**. Both go to the deployment (section 5).

## 2. Callback URL: must match exactly

`/connect` sends `redirect_uri=AURA_GITHUB_OAUTH_CALLBACK_URL` and the token exchange repeats it;
GitHub compares it with the App's callback URL, so they must be identical, character for
character. The path is always `/api/v3/integrations/github/callback`; the host is whichever host
serves the **API**:

| Target | Value |
|---|---|
| Railway control plane | `https://api.aureon-ai.tech/api/v3/integrations/github/callback` |
| VPS stack (nginx edge) | `https://aureon-ai.tech/api/v3/integrations/github/callback` |

On Railway the apex `aureon-ai.tech` does not serve the API (CLAUDE.md, "Current status"), so the
apex value in older examples is wrong for that target. GitHub Apps accept several callback URLs;
register the one you use.

## 3. Permissions the code actually needs

Derived from `aura_core/adapters/github_client.py` and the tools that call it. Set them on the App
(Permissions & events → Repository permissions):

| Permission | Level | Used for | Needed? |
|---|---|---|---|
| Metadata | read | repo listing (`GET /user/repos`, the New-project picker), implicit for every App | required |
| Contents | read & write | read files/trees, `github_create_branch`, `github_commit_files` (git refs/trees/commits) | required for the Engineer |
| Pull requests | read & write | `github_get_pull_request`, `github_create_draft_pull_request` | required for the Engineer |
| Issues | read | `github_get_issue` (`GET /repos/…/issues/{n}`) | optional; that one tool fails without it |
| Actions | read & write | `list_workflow_runs` (read), `deploy_release`/`rollback_release` dispatch (write) | optional; only the AURA_OPS_* deploy tools, which are off unless configured |

`deploy/.env.example` previously listed only Contents, Pull requests and Metadata; Issues and
Actions are the two that line missed. Permission levels per endpoint come from GitHub's
"permissions required for GitHub Apps" page; the docs fetch used while writing this was partly
summarised, so **verify the Issues and Actions rows against that page when registering**.
Nothing else is requested; no account permissions are used (identity comes from `GET /user`).

## 4. "Expire user authorization tokens" (refresh flow) and the code's handling

GitHub Apps issue user tokens that expire (8 hours; refresh token 6 months; GitHub's docs say
expiry is on by default for new Apps and call the option "User-to-server token expiration").
Refresh tokens are single-use. The code handles both modes:

* **Expiry on** (recommended): the callback stores `token_expires_at` and
  `refresh_token_expires_at`. The tools refresh lazily when the access token has expired
  (`Container._build_github_client_resolver`), serialised per user within a process, and a refresh
  that loses a race to another worker adopts that worker's stored result.
* **Expiry off**: no expiry fields are stored, the access token is used until revoked.
* When the access token and refresh token have both expired, or the access token expired and no
  refresh token exists, the tools report "not connected" and `/status` says
  `usable: false` with `reason` `refresh_expired` / `token_expired`. The user has to reconnect.
  A refresh GitHub *rejects* before the stored expiry (revoked grant) is not detectable from
  stored data (`reason` is never `refresh_failed`); the user sees tool failures until they
  reconnect.

## 5. Environment and secrets

| Variable | Needed | Notes |
|---|---|---|
| `AURA_GITHUB_OAUTH_ENABLED=true` | yes | master switch |
| `AURA_GITHUB_OAUTH_CLIENT_ID` | yes | the App's Client ID |
| `AURA_GITHUB_OAUTH_CALLBACK_URL` | yes | section 2; `/connect`, `/callback` answer 503 if any of the three is missing |
| `AURA_GITHUB_OAUTH_CLIENT_SECRET` | yes | the secret. VPS: file secret `deploy/secrets/github_oauth_client_secret` (`…_CLIENT_SECRET_FILE`). Railway: plain variable, or a `…_FILE` that `infrastructure/secret_hydration.py` reads |
| `AURA_SECRETS_ENCRYPTION_KEY` | yes | Fernet key that encrypts stored GitHub tokens (`secrets_crypto.py`). Without it nothing can be stored. Losing or changing it makes stored tokens unreadable (users must reconnect; disconnect then skips the revoke) |
| `AURA_REDIS_URL` | yes when `AURA_WORKERS` > 1 | section 6 |
| `AURA_ENGINEER_AGENT_ROLES` | existing | `/connect` requires the Engineer (audit E5) |

The Engineer must also be reachable for the user (plan/role), or `/connect` answers 403.

## 6. Redis is required with more than one worker

The `state` that binds a callback to the user lives in Redis (`services/github_oauth_state.py`).
Without Redis it falls back to process memory, which only works when `/connect` and `/callback`
reach the same process. The image runs `AURA_WORKERS` (default 4) uvicorn workers, so with no
Redis the callback usually lands on a worker that never saw the state. `/connect` therefore
answers **503** ("GitHub connect needs the shared state store; Redis is not available") when
`AURA_WORKERS` > 1 and Redis is unreachable. Set `AURA_REDIS_URL`, or run `AURA_WORKERS=1`. A
Redis error mid-flow is logged once and degrades the same way. The in-process fallback and the
503 are the only Redis-related behaviours; there is no `/health/ready` entry for this.

## 7. Installing the App on repositories (known gap, G-05)

Authorizing the App for a user is **not** the same as installing it on their repositories. A
user-to-server token reaches only what both the user and the App can access (GitHub docs), i.e.
repositories where the App is installed. The connect flow only authorizes: it never sends the user
to the installation page and always stores `installation_id = NULL`. The in-app text mentions
"repositories you granted when you installed the GitHub App", but nothing makes the user do it.

If the user skips installation: connect succeeds and `/status` says connected and usable, but the
repository picker (`GET /api/v3/integrations/github/repos`) is expected to come back empty or
without their repositories, and tool calls on a repository fail with a 404/403 from GitHub.
**Assumption:** the exact GitHub response for a not-installed repository was not verified. Until
the flow guides installation, tell users to install the App on the repositories they want
(`https://github.com/apps/<app-slug>/installations/new`) before or right after connecting.

## 8. Owner verification checklist (nothing is proven until this is run)

Record the result (date, commit, outcome) in `docs/status/`.

1. Deploy with section 5 set and, on Railway, `AURA_REDIS_URL`. Confirm `GET /health/ready` is healthy.
2. As an Engineer user: Connect in the app → GitHub consent → the AURA confirmation page names
   your AURA email → Connect → "Connected to GitHub as …".
3. `GET /api/v3/integrations/github/status`: `connected: true`, `usable: true`, `reason: "ok"`.
4. `GET /api/v3/integrations/github/repos` lists repositories the App is installed on.
5. Ask the Engineer to read a file and open a draft PR; check the PR's author is the connected user.
6. Disconnect: response `{"disconnected": true, "revoked": true}`; the old token no longer works
   at GitHub. (`revoked: false` means GitHub did not confirm; the local row is gone regardless.)
   Note this ends that access token; the App's authorization stays listed under the user's GitHub
   Settings → Applications until they remove it there.
7. Reconnect as a **different** GitHub account; `/status` shows the new login and the tools use it
   (including on a second request, which may hit another worker).
8. Cancel path: start Connect and press Cancel on GitHub; you should land on an AURA page saying
   you cancelled, not a JSON error. **Assumption:** GitHub redirects with `error=access_denied`
   and `state`, no `code`; the page also covers a bare callback with no parameters.
9. Open the same Connect link twice; the second confirm shows "already submitted", not an error.
10. With `AURA_WORKERS` > 1 and Redis stopped, `/connect` returns 503.
