# Plan: a proper reader for every knowledge source by default

## Goal
The owner asked on 2026-12-14: "Add fetcher for all sources by default, as that happened for the
Europe PMC's site." Until now every `web`, `rss` and `api` source was fetched as one web page.
Sources that are portals or home pages gave one thin document, and sites that block bots gave an
error (S-004-2, Europe PMC). Builds on the combined branch of PR #565, which carries the Europe PMC
reader.

## User decisions (do not re-ask)
- 2026-12-14: every source gets a reader by default, using the site's official API where it has one
  and a better default than a single page where it doesn't (owner, via the coordinator's relay).
- 2026-12-14: the owner sent the Sources table (screenshot), which this plan maps below.

## How a reader is chosen (`aura_core/learning/source_router.py`)
1. `metadata["fetcher"]` when set: an API reader's name (`api:arxiv` ...), `feed`, `sitemap`,
   `crawl`, or `page` for the old one-page fetch.
2. The official-API reader for the source's host.
3. `page` for hosts made only of bulk download files (`dumps.wikimedia.org`).
4. The site reader (`aura_core/learning/site_fetcher.py`): the site's RSS/Atom feed (the URI itself,
   `metadata["feed_url"]`, or a feed the page advertises), else its sitemap (robots.txt
   `Sitemap:` lines, `/sitemap.xml`, `/sitemap_index.xml`), limited to pages under the source's
   own path and newest first, else same-site links two levels deep under that path, else the page.

Every document carries `metadata["fetcher"]`; the refresh report and the console's Sources table
show it per source.

## Network rules (`aura_core/learning/web_fetch.py`)
https only, the same public-address checks and pinned connections as the old fetcher, a fixed
allowed-host list per reader, redirects followed by hand and refused when they leave those hosts,
robots.txt honoured by the site reader (API hosts are documented APIs, so not checked there), 4 MiB
per response, DOCTYPE/ENTITY refused in XML. Site reader: 100 pages, 4 at a time, 5 minutes.

## API readers (`aura_core/learning/open_apis.py`, `europepmc.py`)
| Reader | Hosts | What it reads | Cap |
|---|---|---|---|
| `api:europepmc` | europepmc.org, pmc.ncbi.nlm.nih.gov | open-access articles with abstracts; PMC sources limited to `IN_PMC:y` | 500 |
| `api:arxiv` | arxiv.org, info.arxiv.org | newest papers; default categories cs.AI, cs.CL, cs.LG, cs.SE | 200 |
| `api:pubmed` | pubmed.ncbi.nlm.nih.gov, ncbi.nlm.nih.gov/pubmed and /home/develop | E-utilities: newest abstracts | 200 |
| `api:wikipedia` | *.wikipedia.org, *.wikibooks.org (www.wikibooks.org = en) | plain-text extracts: the named page, a category, a search, else the source's topics (`metadata.topics`, or defaults; since 2026-12-24, was most read) | 100 |
| `api:openalex` | openalex.org | newest open-access works with abstracts | 200 |
| `api:github` | github.com/owner/repo | README and docs files | 150 |
| `api:stackexchange` | stackoverflow.com, *.stackexchange.com, api.stackexchange.com | top-voted questions with their top two answers (CC BY-SA) | 100 |
| `api:huggingface` | huggingface.co | dataset cards: most downloaded, a collection's datasets, or one dataset | 100 |
| `api:worldbank` | worldbank.org | Documents & Reports API: newest English reports with abstracts | 200 |

All caps are also limited by the source's `max_documents`. Readers take optional metadata:
`query`, `filter`, `tags`, `site`.

## The owner's sources (from the 2026-12-14 screenshot)
- API: openalex.org, info.arxiv.org bulk data, ncbi develop/api, huggingface.co/datasets (x2), the
  Hugging Face Arabic collection, api.stackexchange.com docs, stackoverflow.com licensing,
  ar.wikipedia.org, wikibooks.org, worldbank.org home and research, arxiv.org, pubmed, pmc,
  europepmc.org (x2).
- Page only: dumps.wikimedia.org (dump files are many gigabytes each).
- Site reader: wikidata Database_download, commonvoice datasets, Google Dataset Search, masader,
  elpai.idsc.gov.eg, mof.gov.eg, github.com home, docs.github.com licenses, noaa data, data.un.org,
  oecd data, who.int data, gutenberg.org, openstax.org, doabooks.org, the documentation sites
  (python, fastapi, postgresql, qdrant, celery, redis, pytorch, vllm, ollama, flutter, dart,
  docker, modelcontextprotocol.io) and rag-repo.org.

## Known limits
- Sites built in JavaScript (Common Voice, Google Dataset Search, masader) may give little through
  the site reader; they have no public text API.
- github.com's home page is not a repository; register github.com/<owner>/<repo> for the GitHub reader.
- The Stack Exchange, Hugging Face and World Bank readers were tested against recorded responses
  only; the build sandbox cannot reach those hosts. The first refresh after deploy shows each
  source's result.

## Verification
`tests/unit/test_source_fetchers.py` (router choices, network rules, each mode and reader),
`tests/architecture` (web_fetch.py registered as a network module), console `tsc`.

## Fixes after the first production refresh (2026-12-14)
- PubMed efetch answers start with an outside-DTD `<!DOCTYPE>`; `safe_xml` now removes a DOCTYPE
  that has no internal subset. Entity declarations and internal subsets are still refused.
- OpenAlex asks for an API key on every call (since February 2026). Set
  `AURA_LEARNING_OPENALEX_API_KEY` on the services that run the refresh; without it the source
  fails with a report note naming that setting.
- Wikimedia throttles clients without a contact in their User-Agent. The Wikipedia reader names
  `AURA_LEARNING_SOURCE_CONTACT` (default AURA's website), reads one page at a time with
  `maxlag=5`, and waits on 429 as `Retry-After` says.

