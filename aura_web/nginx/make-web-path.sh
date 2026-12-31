#!/bin/sh
# Serve the one web build at /web/ as well as /app/ (docs/plans/aura-new-addresses_plan.md).
#
#   make-web-path.sh <html-root>        # run by aura_web/Dockerfile
#
# The app is built once, for /app/. Everything it loads is relative to the page's <base href>, so
# /web/ needs its own copy of only two files: the page (its base) and the manifest (its id). The
# rest are links to the files under app/, so both paths always serve the same build.
set -eu
root="${1:?usage: make-web-path.sh <html-root>}"
app="${root}/app"
web="${root}/web"

[ -f "${app}/index.html" ] || { echo "no ${app}/index.html" >&2; exit 1; }
rm -rf "${web}"
mkdir "${web}"
for entry in "${app}"/*; do # not dotfiles: they are never served
  name="$(basename "${entry}")"
  case "${name}" in
    index.html | manifest.json) ;;
    *) ln -s "../app/${name}" "${web}/${name}" ;;
  esac
done

sed 's#<base href="/app/">#<base href="/web/">#' "${app}/index.html" > "${web}/index.html"
if [ -f "${app}/manifest.json" ]; then
  sed 's#"id": *"/app/"#"id": "/web/"#' "${app}/manifest.json" > "${web}/manifest.json"
fi

# A real build must say where it lives; the "not built yet" page has no base and needs none.
if [ -f "${app}/main.dart.js" ] && ! grep -q '<base href="/web/">' "${web}/index.html"; then
  echo "${app}/index.html has no <base href=\"/app/\">: the app would not load from /web/" >&2
  exit 1
fi
