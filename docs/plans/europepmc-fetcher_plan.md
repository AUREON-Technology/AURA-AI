# Plan: Europe PMC fetcher

## Goal

Ingest real articles from Europe PMC. Source S-004-2 (`https://europepmc.org/`) was fetched as one
web page: the site's home page, about 300 words of menus. On 2026-12-14 the site refused the fetch
(`HTTPStatusError`), so nothing came in.

## User decisions (do not re-ask)

- 2026-12-14: add a fetcher that reads Europe PMC through its REST API ("Add the fetcher").

## Defaults chosen without asking (each can change)

- Any source whose URI is on `europepmc.org` (or the REST API under `www.ebi.ac.uk/europepmc/`)
  goes to the new fetcher, whatever type it was registered with, so S-004-2 needs no change.
- What it searches: the source's `metadata.query`, else the `query` parameter of its URI
  (`https://europepmc.org/search?query=...`), else the newest open-access articles that have an
  abstract (`OPEN_ACCESS:y AND HAS_ABSTRACT:y sort_date:y`).
- Only open-access articles: `OPEN_ACCESS:y` is added unless the query already names
  `OPEN_ACCESS`. Each document keeps the article's own licence as `article_license`.
- One document per article: title, authors, journal and year, and the abstract. Full text is not
  fetched.
- At most 500 articles per run, or the source's `max_documents` if that is lower.
- Same network policy as the web fetcher: https only, public addresses, pinned connection, no
  redirects.

## Built

- `aura_core/learning/europepmc.py`: `EuropePmcFetcher`, `HostRoutedFetcher`, `search_query`.
- `aura_core/container.py`: web, RSS and API sources go through `HostRoutedFetcher`.

## Verification

- `tests/unit/test_europepmc_fetcher.py`. The API is mocked; the live API is first reached by the
  production refresh after deploy.
- After merge and deploy: run the knowledge refresh and check S-004-2 in its report.

## Out of scope

- Full-text articles, and incremental fetching since the last run.
