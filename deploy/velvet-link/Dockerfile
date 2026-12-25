# The AURA end of the private tunnel to Velvet's database. Velvet's server calls this service over
# HTTPS, and the database then answers on this service's private Railway address only.
# What it does, who sets it up and how to undo it: README.md in this folder.
#
# Railway: root directory `deploy/velvet-link`, public port 8080, variable LINK_LOGIN_HASH.
# Both bases are digest-pinned (jpillora/chisel 1.13.1, alpine 3.23).
FROM docker.io/jpillora/chisel:1.13.1@sha256:4b6e4c590a55d9f6aa733404277d1e5fa5879e9cad324b4a30d9f33dab335c95 AS chisel

FROM docker.io/library/alpine:3.23@sha256:469c9ea410b9215eaee7976ba6c0639039b444be8e5d638f7abbada189971eb2

# nginx checks the login, stunnel speaks Postgres's own TLS, openssl makes its certificate.
RUN apk add --no-cache nginx openssl stunnel

COPY --from=chisel /ko-app/chisel /usr/local/bin/chisel
COPY entrypoint.sh /usr/local/bin/velvet-link

USER 10001:10001

EXPOSE 8080
CMD ["sh", "/usr/local/bin/velvet-link"]
