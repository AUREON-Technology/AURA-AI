# AURA web service (aura.aureon-ai.tech, and web.aureon-ai.tech before it): the AURA web app at /web/ and
# /app/ (the Flutter web build of the mobile app) and the public Desktop IDE install page at /desktop-ide/.
#
# The web app is part of the image like the installer is: .github/workflows/web-app-main-channel.yml
# builds Flutter web and drops it into aura_web/app-build/ (empty in git, only .gitkeep) before
# deploying. With no build there, /app/ shows a plain "not built yet" page. The same build also
# answers at /web/ (nginx/make-web-path.sh, docs/plans/aura-new-addresses_plan.md).
#
# BUILD CONTEXT IS THE REPOSITORY ROOT, not this directory, because the page serves the very file
# scripts/AURA-Desktop-Setup.cmd (one source of truth, no copy to keep in sync):
#
#   docker build -f aura_web/Dockerfile -t aura-web .
#   docker run --rm -e PORT=8080 -p 8080:8080 aura-web      # http://localhost:8080/desktop-ide/install
#
# On Railway: set RAILWAY_DOCKERFILE_PATH=aura_web/Dockerfile and leave the root directory empty.
#
# The finished app is part of the image. aura_web/build-assets/ is empty in git (only .gitkeep);
# .github/workflows/desktop-main-channel.yml builds the Windows installer on a Windows runner and
# drops `aura-desktop-windows-x64-setup.exe` and `latest.json` there before deploying, so a deploy
# replaces the installer and the manifest that describes it in one step. With no build yet the page
# says so and the downloads answer 404.
#
# Static files behind nginx, as the unprivileged user (uid 101). No Node, no database, no secrets.
# The base is pinned by digest (the 1.28-alpine index); update the tag and digest together.

FROM nginxinc/nginx-unprivileged:1.28-alpine@sha256:7377697a821c131a924a7105fafbe7414db4e9fcc77a6f08f776f33f141ec3f8

USER root

# nginx writes its log to stderr, which the platform labels "error". Warnings and worse only: the "start worker
# process" notices of every start are not errors. The grep fails the build if the base's file changes.
RUN sed -i 's#^error_log .*#error_log /var/log/nginx/error.log warn;#' /etc/nginx/nginx.conf; \
    grep -q '^error_log /var/log/nginx/error.log warn;$' /etc/nginx/nginx.conf

COPY aura_web/site/ /usr/share/nginx/html/
COPY scripts/AURA-Desktop-Setup.cmd /usr/share/nginx/html/desktop-ide/download/AURA-Desktop-Setup.cmd
COPY aura_web/build-assets/ /usr/share/nginx/html/desktop-ide/download/
COPY aura_web/app-build/ /usr/share/nginx/html/app/
COPY aura_web/site/app-missing.html /tmp/app-missing.html
COPY aura_web/nginx/security-headers.conf /etc/nginx/snippets/security-headers.conf
COPY aura_web/nginx/security-headers-app.conf /etc/nginx/snippets/security-headers-app.conf
COPY aura_web/nginx/security-headers-plans.conf /etc/nginx/snippets/security-headers-plans.conf
COPY aura_web/nginx/default.conf.template /etc/nginx/templates/default.conf.template
COPY aura_web/nginx/make-web-path.sh /tmp/make-web-path.sh

# Put the served file's SHA-256 on the page, so the number can never disagree with the download.
# Then prove the config is valid at BUILD time: a typo fails the build instead of a deploy.
# `nginx -t` runs as root and leaves a root-owned /tmp/nginx.pid (and *_temp dirs) behind, which
# the unprivileged runtime user could not overwrite: nginx then dies at boot with "Permission
# denied" (found on the first Railway deploy). The last command removes them.
RUN set -eu; \
    sha="$(sha256sum /usr/share/nginx/html/desktop-ide/download/AURA-Desktop-Setup.cmd | cut -d' ' -f1)"; \
    test "${#sha}" -eq 64; \
    sed -i "s/__SETUP_SHA256__/${sha}/" /usr/share/nginx/html/desktop-ide/install.html; \
    ! grep -q '__SETUP_SHA256__' /usr/share/nginx/html/desktop-ide/install.html; \
    if [ ! -f /usr/share/nginx/html/app/index.html ]; then \
      mkdir -p /usr/share/nginx/html/app; \
      cp /tmp/app-missing.html /usr/share/nginx/html/app/index.html; \
    fi; \
    sh /tmp/make-web-path.sh /usr/share/nginx/html; \
    rm -f /tmp/app-missing.html /tmp/make-web-path.sh; \
    chmod -R a+rX /usr/share/nginx/html /etc/nginx/snippets; \
    PORT=8080 AURA_FORWARD_TO=https://aura.aureon-ai.tech AURA_PAGE_URL=https://aureon-ai.tech/projects/aura \
      envsubst '${PORT} ${AURA_FORWARD_TO} ${AURA_PAGE_URL}' < /etc/nginx/templates/default.conf.template > /etc/nginx/conf.d/default.conf; \
    nginx -t; \
    rm /etc/nginx/conf.d/default.conf; \
    rm -rf /tmp/nginx.pid /tmp/*_temp

USER 101

# Railway injects PORT at run time; the entrypoint renders the template with it.
ENV PORT=8080
# The move to aura.aureon-ai.tech (docs/plans/aura-new-addresses_plan.md): both empty until it is switched on.
ENV AURA_FORWARD_TO= AURA_PAGE_URL=
EXPOSE 8080
