# Private tunnel to Velvet's database

AURA reads Velvet's Postgres to answer questions about the shop. With this tunnel Velvet's server calls
out to AURA, so the database needs no open port, no firewall rule and no change of its own.

```
Velvet's server                          Railway, service velvet-link
velvet_postgres <- velvet_link --HTTPS--> nginx -> chisel <- stunnel <-- private network -- AURA-AI
                          velvet-link.aureon-ai.tech
```

| File | Where it runs |
|---|---|
| `Dockerfile`, `entrypoint.sh` | Railway service `velvet-link`, built from this folder |
| `velvet-server/docker-compose.yml` | Velvet's server, as its own Docker project `velvet-link` |
| `smoke.sh` | CI: both ends against a throwaway Postgres |

The tunnel itself is [Chisel](https://github.com/jpillora/chisel) 1.13.1, pinned by digest at both ends.

## What protects it

- **The password never leaves Velvet's server.** Its end makes one on the first start and keeps it in a
  Docker volume. The service knows only its SHA-512 hash, `LINK_LOGIN_HASH`, and nobody can sign in with
  that. The password has 256 random bits, so the hash can't be guessed back. On Velvet's server itself,
  someone with a shell can read the password from the running program's arguments.
- **nginx checks it** before anything else sees a request. Only `/health` is open.
- **One door.** The login can open Chisel's port 5433 inside this service and nothing else, so a break-in
  on Velvet's server gives no way into AURA's network. Chisel's own login, `velvet:velvet`, is no secret:
  Chisel listens on `127.0.0.1`, behind nginx.
- **Encrypted all the way to Velvet's server.** AURA asks for `sslmode=require`. Velvet's database has
  encryption off, so stunnel adds it at Railway, and from there HTTPS carries the data. The last step,
  from `velvet_link` to the database, stays inside one Docker network on Velvet's server. Velvet's end
  checks the HTTPS certificate of `velvet-link.aureon-ai.tech`. `verify-full` can't be used from AURA:
  the inner certificate is made anew at each start.
- AURA still signs in to Postgres as `aura_ro`, which can only read.

## Railway settings

Root directory `deploy/velvet-link`, custom domain `velvet-link.aureon-ai.tech` on port 8080, health check
`/health`, one replica, no Railway TCP proxy. One variable, `LINK_LOGIN_HASH`; the service refuses to
start without it. One replica only: the tunnel lands on one copy, and AURA's connection could go to another.

## Setting it up

1. Start `velvet-server/docker-compose.yml` on Velvet's server as the Docker project `velvet-link`, for
   example in Hostinger's Docker Manager. It joins Velvet's network `velvet_default` and restarts nothing.
2. Its log shows one line, `LINK_LOGIN_HASH=...`. Set that variable on the Railway service and deploy it.
3. The project's log says `Connected` within a minute.
4. In AURA's console, add the source with the address
   `postgresql://velvet-link.railway.internal:5432/velvet_db`, user `aura_ro`, and test it.
5. When step 4 is healthy, remove the firewall rule for port 5432 if it is still there.

A deploy of the shop leaves the tunnel alone. `docker compose down` in Velvet's own folder says that its
network is still in use; the shop's containers stop all the same, and the next `up` reuses the network.

To change the password: stop the project, delete its volume `velvet-link_login`, start it again and put
the new hash into Railway.

## Undoing it

Stop the Docker project `velvet-link`, delete the Railway service, and remove the two `velvet-link` DNS
records. Velvet's own project was never changed.
