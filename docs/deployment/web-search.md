# Web search and page reading on Railway

How to switch on AURA's online tools: `web_search` (find pages), `fetch_url` (read one) and
`research_topic` (both, plus the user's own knowledge, into a cited report). Design and security
rules: ADR-042 and its amendment 1.

**Status (2026-12-13):** none of this is on in production. AURA-AI sets neither
`AURA_WEB_SEARCH_URL` nor `AURA_TOOLS_HTTP_ALLOWED_HOSTS`, so `web_search` and `fetch_url` are not
registered and `research_topic` searches only the user's knowledge base (its report says
"web search was not used: not registered in this deployment"). There is no browser tool:
`tools/open/browser_subagent.py` is deferred by ADR-036 and registered nowhere.

## Steps (owner)

1. **Create the search service.** In the Railway project, add a service from this repository with
   root directory `deploy/searxng` (it builds `deploy/searxng/Dockerfile`; `railway.json` there sets
   the health check to `/healthz`). Name it `searxng`. **Do not generate a public domain**: only
   AURA-AI talks to it, over the private network.
2. **Give it a secret.** On the `searxng` service set `SEARXNG_SECRET` to a long random string
   (for example `openssl rand -hex 32`). It signs SearXNG's own cookies and nothing of AURA's.
3. **Point AURA-AI at it, and choose what it may read.** On the AURA-AI service set:

   | Variable | Value | Why |
   |---|---|---|
   | `AURA_WEB_SEARCH_URL` | `http://searxng.railway.internal:8080` | Registers `web_search`. |
   | `AURA_TOOLS_HTTP_ALLOWED_HOSTS` | `*` | Registers `fetch_url` for any public https host (amendment 1). Use a list of hosts instead to keep it narrow. |
   | `AURA_TOOLS_DAILY_CAPS` | `web_search=50,fetch_url=100` | Calls per person per UTC day; the per-plan numbers are yours to choose. |
   | `AURA_WEB_SEARCH_LANGUAGE` | optional, e.g. `en` | Leave empty for SearXNG's default. |

   Setting these redeploys AURA-AI.
4. **Check it.** After the deploy, AURA-AI's deploy log lists `tool registered` for `web_search`
   and `fetch_url`, and `GET /api/v3/agents` no longer lists them under `unavailable_tools`. Ask the
   Research Agent a question that needs the web: the report's coverage section should list
   `web_search` and `fetch_url` under tools used and at least one source read as "full page".

## What the tools will and will not do

* `web_search` talks to `<AURA_WEB_SEARCH_URL>/search` and nowhere else; the model supplies only the
  query text. Results are untrusted text and taint the turn.
* `fetch_url` reads https only, on the default port, never an internal or Railway-private name, never
  `aureon-ai.tech` or its subdomains, and checks every DNS answer (no private addresses) for the
  first URL and for each of up to 5 redirects. Pages are capped at 1 MB, PDFs at 25 MB (read in full
  or refused).
* Given a search's results, `fetch_url` moves on to another site when one refuses, is missing or is slow: at
  most three pages and six tries in an answer, each try counted in the daily cap. A site that refused is not
  asked again in that answer.
* After a turn has read outside content, an open-web `fetch_url` opens only addresses `web_search`
  returned in that turn, so a page cannot send the next fetch somewhere of its own choosing.

## Rollback

Unset `AURA_WEB_SEARCH_URL` and `AURA_TOOLS_HTTP_ALLOWED_HOSTS` on AURA-AI: both tools disappear on the
next deploy and `research_topic` goes back to local knowledge only. The `searxng` service can then be
removed.
