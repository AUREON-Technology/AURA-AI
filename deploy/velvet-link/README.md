# Private tunnel to Velvet's database

AURA reads Velvet's Postgres to answer questions about the shop. Railway gives AURA no fixed outgoing
address on the current plan, so a firewall rule for one address stops working when the address changes
(it did on 2026-12-22). With this tunnel Velvet's server calls out to AURA, and its database port can
stay closed.

```
Velvet's server                       Railway
velvet_postgres <- velvet_link  --HTTPS-->  velvet-link  <-- private network --  AURA-AI
                                 velvet-link.aureon-ai.tech
```

The program at both ends is [Chisel](https://github.com/jpillora/chisel) 1.13.1, pinned by digest.

| File | Where it runs |
|---|---|
| `Dockerfile`, `entrypoint.sh` | Railway service `velvet-link`, built from this folder |
| `velvet-server/docker-compose.yml`, `velvet-server/setup.sh` | Velvet's server, copied into `/opt/velvet-link` |

## What protects it

- The public address accepts one login, `velvet`, with a random password. That login can open port 5432
  of this service and nothing else, so a break-in on Velvet's server gives no way into AURA's network.
- Velvet's end checks the HTTPS certificate and the service's own key.
- The database port shows up on Railway's private network only. AURA still signs in to Postgres as
  `aura_ro`, which can only read, and the connection stays encrypted end to end (`sslmode=require`).
  `verify-full` can't be used here: the certificate names a public host, not the private one.

## Railway settings

Root directory `deploy/velvet-link`, custom domain `velvet-link.aureon-ai.tech` on port 8080, health
check `/health`, one replica, no Railway TCP proxy. Variables `LINK_PASSWORD` and `LINK_KEY`: the owner
enters both, from what `setup.sh` prints. The service refuses to start without them. One replica only:
the tunnel lands on one copy, and AURA's connection could go to another.

## Setting it up

1. On Velvet's server, put the two `velvet-server` files in `/opt/velvet-link` and run `bash setup.sh`.
   It prints the two values for Railway and says whether the database's encryption is on.
2. Enter the two values in Railway and deploy the service.
3. Start Velvet's end: `docker compose up -d` in `/opt/velvet-link`. `docker compose logs` says `Connected`.
4. In AURA's console, add the source with the address
   `postgresql://velvet-link.railway.internal:5432/velvet_db`, user `aura_ro`, and test it.
5. Only when step 4 is healthy: close the database port (the published port and the firewall rule).

If encryption is off, turn it on in `docker-compose.override.yml` beside Velvet's own compose file.
Velvet's deploy runs plain `docker compose up`, which loads that name by itself and drops any other
extra file.

## Undoing it

`docker compose down` in `/opt/velvet-link`, delete the Railway service, and remove the two
`velvet-link` DNS records. Open the port again first if AURA still needs the database.
