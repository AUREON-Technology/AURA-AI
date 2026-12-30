# ADR-088 — Remote Control pairing: the 12-character key, who redeems it, and what a paired phone may do

> **Numbering:** this ADR was 073 until 2026-12-24 (KAN-278). Older documents that say "ADR-073" about Remote
> Control pairing mean this one; ADR-073 is now field encryption only.

**Status:** Proposed 2026-12-06 (OD1 decided as D3 the same day; still Proposed until the owner accepts). **Not Accepted: the owner accepts.** · **Reads with:** ADR-006 (trust channels), ADR-011 (desktop Engineer agent), ADR-072 (cloud sessions) · **Specs:** `docs/superpowers/specs/2026-12-04-aura-desktop-ide-redesign-design.md` (O4, O5, O7, O8, 4.2–4.5, 8), `2026-12-05-ide-remote-shared-contract.md` (A5), `2026-12-05-aura-ide-desktop-design.md` (A6) · **Decision record:** `docs/module-readiness/client-ui/all-clients/2026-12-06/02-business-interview-and-decisions.md` (D2, OD1) · **Requirements:** SEC-001..006 in `03-requirements-and-acceptance-criteria.md`.

Spec 12-04 s.8 requires an ADR before the IDE's Remote Control (phase 4) is called built. This is it. It records what is built on branch `claude/wp02-remote-control-pairing` and the one thing still undecided (SEC-002).

## Context

A phone and a signed-in desktop IDE become a *link* (`/api/v3/remote/*`, `domain/remote.py`). The link lets the phone read what the IDE publishes and send messages and stops. What lets a phone *act* on the computer is separate: the local daemon (`aura_hostd`) refuses every remote task unless the person switched Remote Control on at that computer, and it refuses every remote command or write that did not carry `confirmed: true`, the backend's word that the person approved that exact call on the phone (D-10, D-10c).

Before this ADR the key was six characters (`A7K-92X`), the IDE app redeemed it over HTTP, there was no terminal switch, and the 12-04 spec's O5 would have allowed auto-approving file edits from the phone.

## Decisions

1. **The key is `XXXX-XXXX-XXXX`: 12 characters from the existing no-lookalike alphabet** (`ABCDEFGHJKMNPQRSTUVWXYZ23456789`, 31 symbols). The phone shows it, the person types it into the IDE. Single use, valid 10 minutes, only redeemable by the account that made it. Redeem accepts any case and any hyphen or space placement and answers a wrong, expired, used or foreign key with the same 400. *Reverses A5/A6 (six characters).*
   * **Entropy.** 31^12 is about 7.9e17 (about 59.5 bits); the six-character key was 31^6, about 8.9e8 (about 29.8 bits).
   * **Attempt cap.** Unchanged: 5 wrong tries per account per 10 minutes, then 429 (`FAILED_ACCEPTS`), keys 10 per hour per account. A key lives 10 minutes, so an attacker signed in as the same account gets about 5 guesses at one key. Chance of a hit: about 6e-18 per key now, about 5.6e-9 before. The cap, not the length, is the control against online guessing; the length makes the cap's arithmetic comfortable, and a key read aloud or photographed is still the weak point either way.
   * **Migration 0049** widens `aura_remote_keys.key` from `CHECK (length = 6)` to `IN (6, 12)` so a key still pending at deploy time does not block the upgrade (it cannot be redeemed after it and expires in 10 minutes). Downgrade deletes the 12-character rows and restores the 0044 check exactly.
2. **No auto-approve (supersedes O5 and O6).** The daemon keeps `_requireRemoteConfirmation`: every remote `run`, `write_file` and `write_files` needs the phone's confirmation of that exact call. The phone's "Auto-approve" row stays greyed. Nothing in this change adds a path that skips the confirmation.
3. **"Allow terminal commands from phone" is a daemon-side switch, off by default** (O8, built). It is `remote_terminal` in the daemon's `config.json`, so it is per computer and survives re-pairing. It changes only through the daemon's loopback, token-guarded `POST /remote_terminal`, which the IDE's Settings > Remote Control calls (turning it on asks first). Nothing the backend sends can change it. The daemon refuses a remote task's `run` with `remote_terminal_disabled` *before* it looks at the phone's confirmation, so an approved command is still refused while the switch is off. It does not affect file edits, and never applies to a task started on the computer itself. An unreadable config counts as off.
4. **"Require approval for each action" (O8) is decided and built (OD1 became D3, 2026-12-06).** Off by default. When on, the daemon also holds every remote command, write, delete and rename for the person's approval on the computer (the existing approval queue the IDE already shows), **on top of** the phone's own approval, which is never skipped; the phone's `confirmed: true` is still checked first. A denial or timeout on the computer is a refusal the phone sees. It is `remote_local_approval` in `config.json`, changed only by the loopback `POST /remote_local_approval`. An unreadable config counts as **on**, so a broken file cannot loosen it. It is a floor that only adds a question, never a way around one.
5. **Wording:** the feature is "Remote Control" on both sides (O4); "Pair mobile" is removed from the strings, and a test reads both arb files for it.
6. **Where the link lives.** `PostgresRemoteControlStore` (migration 0044) whenever the backend runs on Postgres, so links and pending keys survive a restart and are shared by workers. Only the in-memory adapter, used by the default test suite and local runs, drops them. The 2026-12-05 desktop spec s.5.5 was written before that and says otherwise; it is annotated.

7. **One phone and one computer have one link (amendment 2026-12-30).** Redeeming a key for a computer that already has a
   link with the same device name, platform and phone name refreshes the oldest such link and returns it. Before, each
   pairing made another link, the phone listed one computer twice, and sessions stored under the first link refused
   updates sent under the second. The names are the only identity available: the daemon's id changes each time it signs
   in, and the app sends no phone name yet. Two computers with one name and platform on one account therefore share a link.

## Open: who redeems the key (SEC-002) — needs the owner

Spec 12-04 s.4.3 wants the **local daemon** to redeem the key, so the IDE app never holds the credential that spends it. That is **not built**, because it needs a protocol decision:

* The daemon's token is a device token with `scope: host_agent`, refused on every HTTP route except the `/api/v3/host/agent` WebSocket (`services/jwt_auth.py`, `allowed_token_scopes`). `POST /remote/pair/accept` is therefore unreachable for it.
* The WebSocket is backend-to-daemon RPC; the daemon has no frame for "redeem this key".

Options for the owner:
 * (a) Add a `host_agent` frame, e.g. `{"type": "pair_accept", "key": ...}`, that the backend answers using the socket's already-authenticated user. No new HTTP scope; the daemon never needs a user token. Needs a new frame in the daemon protocol (ADR-011) and a hostd control route the IDE calls with the typed key.
 * (b) Allow `host_agent` tokens on `/remote/pair/accept` only. Smaller change, but it widens a scope that is deliberately narrow.
 * (c) Leave redemption in the IDE app, as today, and accept that the app's user token spends the key. It is the same account that made the key.

Recommendation: (a). Until decided, the IDE keeps redeeming over HTTP and the dialog is unchanged apart from the 12-character key.

## Consequences

* A key is harder to type (12 characters) in exchange for a wider margin against guessing.
* A phone that is paired can still do nothing without the computer's Remote Control switch, the terminal switch for commands, and the phone's per-call confirmation; with D3 on, also the person's approval on the computer. Each is a separate floor.
* The backend's `api/remote_control.py` docstring ("a link grants no power over the computer") stays true.

## Not proven

TESTED locally (backend unit tests, hostd tests with the real control server and the real socket wiring, client widget tests). Not run in CI, not proven live: a real phone and a real computer pairing is the owner's report in `docs/reports/`. Migration 0049 was run against a throwaway Postgres 16: `tests/load/test_migration_roundtrip_postgres.py` (every revision downgrades and re-applies) and `tests/load/test_remote_control_postgres.py` (7 tests, with 12-character keys) passed.
