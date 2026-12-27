#!/bin/sh
# Starts the AURA end of the tunnel (README.md). It refuses to start rather than run open.
#
#   internet -> nginx :8080 (checks the login)  -> chisel 127.0.0.1:8081
#   AURA-AI  -> stunnel :5432 (Postgres's TLS)  -> chisel 127.0.0.1:5433 -> Velvet's database
set -eu

fail() {
    echo "velvet-link: $1" >&2
    exit 1
}

# Only a hash of the password lives here. The password itself never leaves Velvet's server.
hash="${LINK_LOGIN_HASH:-}"
wrong="LINK_LOGIN_HASH is missing or isn't the line that velvet-server prints"
case "$hash" in *[!A-Za-z0-9./$]*) fail "$wrong" ;; esac # a second line would be a second login
printf '%s' "$hash" | grep -Eqx '[$]6[$][A-Za-z0-9./]{8,16}[$][A-Za-z0-9./]{86}' || fail "$wrong"

umask 077
run="$(mktemp -d)"
printf 'velvet:%s\n' "$hash" > "$run/login"
unset LINK_LOGIN_HASH AUTH CHISEL_KEY CHISEL_KEY_FILE hash

# nginx has already checked who is calling, so this inner login is fixed and no secret. It is here to
# limit the caller to one door: without this file Chisel would let Velvet's server reach everything on
# AURA's private network.
printf '{"velvet:velvet": ["^R:127\\\\.0\\\\.0\\\\.1:5433$"]}\n' > "$run/users.json"

cat > "$run/nginx.conf" <<NGINX
daemon off;
worker_processes 1;
pid $run/nginx.pid;
error_log stderr warn;
events { worker_connections 128; }
http {
    access_log off;
    server_tokens off;
    client_body_temp_path $run/body;
    proxy_temp_path $run/proxy;
    fastcgi_temp_path $run/fastcgi;
    uwsgi_temp_path $run/uwsgi;
    scgi_temp_path $run/scgi;
    server {
        listen 8080;
        location = /health { proxy_pass http://127.0.0.1:8081; }
        location / {
            auth_basic velvet-link;
            auth_basic_user_file $run/login;
            proxy_pass http://127.0.0.1:8081;
            proxy_http_version 1.1;
            proxy_set_header Upgrade \$http_upgrade;
            proxy_set_header Connection upgrade;
            proxy_set_header Authorization "";
            proxy_read_timeout 1h;
            proxy_send_timeout 1h;
        }
    }
}
NGINX

# AURA asks for an encrypted connection and Velvet's database doesn't offer one, so it is added here.
# The certificate is made at each start: sslmode=require encrypts and doesn't check the name.
openssl req -x509 -newkey rsa:2048 -nodes -days 3650 -subj /CN=velvet-link \
    -keyout "$run/key.pem" -out "$run/cert.pem" 2>/dev/null || fail "couldn't make the certificate"

# `:::` takes IPv6 and IPv4: Railway's older environments resolve private names to IPv6 only.
cat > "$run/stunnel.conf" <<STUNNEL
foreground = yes
pid =
syslog = no
debug = warning
[postgres]
accept = ${LINK_POSTGRES_LISTEN:-:::5432}
connect = 127.0.0.1:5433
protocol = pgsql
cert = $run/cert.pem
key = $run/key.pem
STUNNEL

chisel server --host 127.0.0.1 --port 8081 --reverse --keepalive 25s --authfile "$run/users.json" &
tunnel=$!
stunnel "$run/stunnel.conf" &
postgres=$!
nginx -e stderr -c "$run/nginx.conf" &
door=$!
trap 'kill "$tunnel" "$postgres" "$door" 2>/dev/null; exit 0' TERM INT

# If one of the three stops, the others stop too, and Railway starts the service again.
while kill -0 "$tunnel" 2>/dev/null && kill -0 "$postgres" 2>/dev/null && kill -0 "$door" 2>/dev/null; do
    sleep 2 &
    wait $! || true
done
kill "$tunnel" "$postgres" "$door" 2>/dev/null || true
fail "one of its programs stopped"
