# SearXNG for AURA's `web_search` tool (ADR-042): the operator's own search server, reached over the
# private network only. Built from this repository so the settings travel with the code; the base is
# digest-pinned like every other image here (searxng/searxng 2026.12.12-24d2ed53d).
#
# Railway: create a service from this repo with root directory `deploy/searxng`, give it NO public
# domain, set SEARXNG_SECRET (any long random string), then set on AURA-AI
#   AURA_WEB_SEARCH_URL=http://<service-name>.railway.internal:8080
# Runbook: docs/deployment/web-search.md.
FROM docker.io/searxng/searxng:2026.12.12-24d2ed53d@sha256:2c7656ab9a5f6d50783c9345174d126c070de859ac784045b603b90db7effcd0

COPY settings.yml /etc/searxng/settings.yml

# The container's server is granian, which reads GRANIAN_* (not SEARXNG_BIND_ADDRESS/SEARXNG_PORT,
# searxng/searxng discussion #5806). "::" listens on IPv6 as well, which Railway's private network uses.
ENV GRANIAN_HOST=:: \
    GRANIAN_PORT=8080

EXPOSE 8080
