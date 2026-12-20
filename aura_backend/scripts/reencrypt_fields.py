#!/usr/bin/env python3
"""One-shot re-encryption of sensitive columns at rest (P1.2/P5.1).

Seals every row the current data key would store differently:

* **legacy plaintext** -- memories and personal-OS records written before
  ``AURA_DATA_ENCRYPTION_KEYS`` was configured (the stores read these fine and seal them lazily on
  their next write; this script does the rest in one pass instead of waiting);
* **rows under a retired key** -- after prepending a new key to ``AURA_DATA_ENCRYPTION_KEYS``,
  rows still sealed under an older one. Run this, confirm it reports nothing left, and only then
  drop the old key.

Covers ``aura_memories.content``, ``aura_personal_os_records.fields``, ``aura_cloud_sessions.payload``,
``aura_generated_documents.title``/``.content`` (ADR-074), ``aura_subscriptions.card_token``/``.customer_profile_id`` (SEC-002) and -- since ADR-032 --
``aura_user_data_keys.wrapped_key`` (each user's data key, wrapped by these same keys), for every owner. The third-party-secret tables rotate under their own key set,
``AURA_SECRETS_ENCRYPTION_KEY`` (comma-separated, newest first): ``aura_connector_credentials`` and the
GitHub OAuth tokens in ``github_identities``. ``--tables data`` / ``--tables secrets`` run one group. Re-wrapping a data key changes only its wrapping: the ``gcm2`` ciphertext in the synced
tables is sealed with the data key itself and is untouched. Server-side encryption at rest, not
end-to-end: see ``aura_core/adapters/field_crypto.py``.

Properties:

* **Idempotent.** A row already sealed under the primary key is skipped by the ``SELECT`` itself
  (its envelope names the key id), so a second run finds nothing to do.
* **Batched.** Keyset pagination on ``id``, one transaction per batch.
* **Safe against concurrent writes.** Each ``UPDATE`` is conditional on the column still holding
  the value that was read; if the app rewrote the row meanwhile (which already seals it under
  the primary key), the update matches nothing and the row counts as ``raced``.
* **Never prints content.** Row ids and counts only.
* ``--dry-run`` reads and decrypts every candidate row -- proving the configured keys can open
  everything -- and writes nothing.

Usage (inside the gateway container, which has the database URL and key files)::

    docker compose -p aura -f deploy/docker-compose.prod.yml exec gateway \\
        python scripts/reencrypt_fields.py --dry-run
    docker compose -p aura -f deploy/docker-compose.prod.yml exec gateway \\
        python scripts/reencrypt_fields.py

Exit status: 0 on success, 1 if any row could not be decrypted (tampered, or sealed under a key
that is no longer configured -- the ids are listed), 2 if no data key is configured.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

# `python scripts/reencrypt_fields.py` puts scripts/ on sys.path, not the backend root.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


@dataclass
class TableReport:
    table: str
    examined: int = 0
    plaintext: int = 0
    rotated: int = 0
    written: int = 0
    raced: int = 0
    failed_ids: list[str] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return {
            "table": self.table,
            "examined": self.examined,
            "plaintext": self.plaintext,
            "old_key": self.rotated,
            "written": self.written,
            "raced": self.raced,
            "failed": len(self.failed_ids),
            "failed_ids": self.failed_ids[:50],
        }


async def _table_exists(conn: Any, name: str) -> bool:
    return bool(await conn.fetchval("SELECT to_regclass($1) IS NOT NULL", name))


async def _reencrypt_memories(pool: Any, cipher: Any, *, batch: int, dry_run: bool) -> TableReport:
    from aura_core.adapters.field_crypto import ENVELOPE_PREFIX
    from aura_core.adapters.postgres_store import PostgresMemoryStore
    from aura_core.domain.errors import AuraError

    report = TableReport("aura_memories")
    current = f"{ENVELOPE_PREFIX}{cipher.primary_key_id}:%"
    last_id = ""
    async with pool.acquire() as conn:
        if not await _table_exists(conn, "aura_memories"):
            return report
        while True:
            rows = await conn.fetch(
                "SELECT id, owner_id, content FROM aura_memories "
                "WHERE id > $1 AND content NOT LIKE $2 ORDER BY id LIMIT $3",
                last_id, current, batch,
            )
            if not rows:
                break
            last_id = rows[-1]["id"]
            async with conn.transaction():
                for row in rows:
                    report.examined += 1
                    stored = row["content"]
                    context = PostgresMemoryStore.encryption_context(row["id"], row["owner_id"])
                    try:
                        plaintext = cipher.decrypt(stored, context=context)
                    except AuraError:
                        report.failed_ids.append(row["id"])
                        continue
                    if cipher.is_encrypted(stored):
                        report.rotated += 1
                    else:
                        report.plaintext += 1
                    if dry_run:
                        continue
                    status = await conn.execute(
                        "UPDATE aura_memories SET content = $1 WHERE id = $2 AND content = $3",
                        cipher.encrypt(plaintext, context=context), row["id"], stored,
                    )
                    if status.endswith(" 1"):
                        report.written += 1
                    else:
                        report.raced += 1
    return report


async def _reencrypt_personal_os(
    pool: Any, cipher: Any, *, batch: int, dry_run: bool
) -> TableReport:
    from aura_core.adapters.field_crypto import ENVELOPE_PREFIX, JSON_ENVELOPE_KEY
    from aura_core.adapters.postgres_personal_os import PostgresPersonalOsStore
    from aura_core.domain.errors import AuraError

    report = TableReport("aura_personal_os_records")
    current = f"{ENVELOPE_PREFIX}{cipher.primary_key_id}:%"
    last_id = ""
    async with pool.acquire() as conn:
        if not await _table_exists(conn, "aura_personal_os_records"):
            return report
        while True:
            # `fields->>'_aura_enc'` is the one JSONB operator this feature uses, and only on the
            # envelope key to find rows not yet sealed under the primary key -- never on content.
            rows = await conn.fetch(
                "SELECT id, owner_id, fields::text AS fields FROM aura_personal_os_records "
                "WHERE id > $1 AND COALESCE(fields->>$2, '') NOT LIKE $3 "
                "ORDER BY id LIMIT $4",
                last_id, JSON_ENVELOPE_KEY, current, batch,
            )
            if not rows:
                break
            last_id = rows[-1]["id"]
            async with conn.transaction():
                for row in rows:
                    report.examined += 1
                    stored_text = row["fields"]
                    stored = json.loads(stored_text)
                    context = PostgresPersonalOsStore.encryption_context(row["id"], row["owner_id"])
                    try:
                        fields = cipher.decrypt_mapping(stored, context=context)
                    except (AuraError, ValueError):
                        report.failed_ids.append(row["id"])
                        continue
                    if cipher.is_encrypted_mapping(stored):
                        report.rotated += 1
                    else:
                        report.plaintext += 1
                    if dry_run:
                        continue
                    status = await conn.execute(
                        "UPDATE aura_personal_os_records SET fields = $1::jsonb "
                        "WHERE id = $2 AND fields = $3::jsonb",
                        json.dumps(cipher.encrypt_mapping(fields, context=context)),
                        row["id"], stored_text,
                    )
                    if status.endswith(" 1"):
                        report.written += 1
                    else:
                        report.raced += 1
    return report


async def _rewrap_user_data_keys(
    pool: Any, cipher: Any, *, batch: int, dry_run: bool
) -> TableReport:
    """Re-wrap each user's data key (ADR-032) under the primary KEK. Never prints a key."""
    from aura_core.adapters.field_crypto import ENVELOPE_PREFIX
    from aura_core.adapters.user_data_keys import DataKeyWrapper
    from aura_core.domain.errors import AuraError

    report = TableReport("aura_user_data_keys")
    wrapper = DataKeyWrapper(cipher)
    current = f"{ENVELOPE_PREFIX}{cipher.primary_key_id}:%"
    last = ("", "")
    async with pool.acquire() as conn:
        if not await _table_exists(conn, "aura_user_data_keys"):
            return report
        while True:
            rows = await conn.fetch(
                "SELECT owner_id, kid, wrapped_key FROM aura_user_data_keys "
                "WHERE (owner_id, kid) > ($1, $2) AND wrapped_key NOT LIKE $3 "
                "ORDER BY owner_id, kid LIMIT $4",
                last[0], last[1], current, batch,
            )
            if not rows:
                break
            last = (rows[-1]["owner_id"], rows[-1]["kid"])
            async with conn.transaction():
                for row in rows:
                    report.examined += 1
                    label = f"{row['owner_id']}/{row['kid']}"
                    stored = row["wrapped_key"]
                    try:
                        key = wrapper.unwrap(row["owner_id"], row["kid"], stored)
                    except AuraError:
                        report.failed_ids.append(label)
                        continue
                    if cipher.is_encrypted(stored):
                        report.rotated += 1
                    else:
                        report.plaintext += 1
                    if dry_run:
                        continue
                    status = await conn.execute(
                        "UPDATE aura_user_data_keys SET wrapped_key = $1, kek_id = $2 "
                        "WHERE owner_id = $3 AND kid = $4 AND wrapped_key = $5",
                        wrapper.wrap(row["owner_id"], row["kid"], key), cipher.primary_key_id,
                        row["owner_id"], row["kid"], stored,
                    )
                    if status.endswith(" 1"):
                        report.written += 1
                    else:
                        report.raced += 1
    return report


async def _reencrypt_cloud_sessions(
    pool: Any, cipher: Any, *, batch: int, dry_run: bool
) -> TableReport:
    """``aura_cloud_sessions.payload`` (ADR-072): the same ``{"_aura_enc": ...}`` JSONB shape as the
    personal-OS records, bound to ``cloud_session:<owner>:<session>``."""
    from aura_core.adapters.field_crypto import ENVELOPE_PREFIX, JSON_ENVELOPE_KEY
    from aura_core.adapters.postgres_cloud_sessions import PostgresCloudSessionStore
    from aura_core.domain.errors import AuraError

    report = TableReport("aura_cloud_sessions")
    current = f"{ENVELOPE_PREFIX}{cipher.primary_key_id}:%"
    last = ("", "")
    async with pool.acquire() as conn:
        if not await _table_exists(conn, "aura_cloud_sessions"):
            return report
        while True:
            rows = await conn.fetch(
                "SELECT owner_id, session_id, payload::text AS payload FROM aura_cloud_sessions "
                "WHERE (owner_id, session_id) > ($1, $2) AND COALESCE(payload->>$3, '') NOT LIKE $4 "
                "ORDER BY owner_id, session_id LIMIT $5",
                last[0], last[1], JSON_ENVELOPE_KEY, current, batch,
            )
            if not rows:
                break
            last = (rows[-1]["owner_id"], rows[-1]["session_id"])
            async with conn.transaction():
                for row in rows:
                    report.examined += 1
                    label = f"{row['owner_id']}/{row['session_id']}"
                    stored_text = row["payload"]
                    stored = json.loads(stored_text)
                    context = PostgresCloudSessionStore.encryption_context(row["owner_id"], row["session_id"])
                    try:
                        payload = cipher.decrypt_mapping(stored, context=context)
                    except (AuraError, ValueError):
                        report.failed_ids.append(label)
                        continue
                    if cipher.is_encrypted_mapping(stored):
                        report.rotated += 1
                    else:
                        report.plaintext += 1
                    if dry_run:
                        continue
                    status = await conn.execute(
                        "UPDATE aura_cloud_sessions SET payload = $1::jsonb "
                        "WHERE owner_id = $2 AND session_id = $3 AND payload = $4::jsonb",
                        json.dumps(cipher.encrypt_mapping(payload, context=context)),
                        row["owner_id"], row["session_id"], stored_text,
                    )
                    if status.endswith(" 1"):
                        report.written += 1
                    else:
                        report.raced += 1
    return report


async def _reencrypt_generated_documents(
    pool: Any, cipher: Any, *, batch: int, dry_run: bool
) -> TableReport:
    """``aura_generated_documents.title`` and ``.content`` (ADR-074): the agent-written PDFs. A row
    is rotated when either column is not sealed under the primary key. Documents are up to 10 MB,
    so a batch here is at most ``_DOCUMENT_BATCH`` rows whatever ``--batch-size`` says."""
    from aura_core.adapters.field_crypto import ENVELOPE_PREFIX
    from aura_core.adapters.postgres_generated_documents import encryption_context
    from aura_core.domain.errors import AuraError

    report = TableReport("aura_generated_documents")
    current = f"{ENVELOPE_PREFIX}{cipher.primary_key_id}:"
    current_bytes = current.encode("ascii")
    limit = max(1, min(batch, _DOCUMENT_BATCH))
    last = ""
    async with pool.acquire() as conn:
        if not await _table_exists(conn, "aura_generated_documents"):
            return report
        while True:
            rows = await conn.fetch(
                "SELECT id, owner_id, title, content, preview FROM aura_generated_documents "
                "WHERE id > $1 AND (left(title, $2) <> $3 OR substring(content from 1 for $2) <> $4 "
                "OR (preview IS NOT NULL AND substring(preview from 1 for $2) <> $4)) "
                "ORDER BY id LIMIT $5",
                last, len(current), current, current_bytes, limit,
            )
            if not rows:
                break
            last = rows[-1]["id"]
            async with conn.transaction():
                for row in rows:
                    report.examined += 1
                    stored_title, stored_content = row["title"], bytes(row["content"])
                    stored_preview = bytes(row["preview"]) if row["preview"] is not None else None
                    try:
                        title = cipher.decrypt(
                            stored_title, context=encryption_context(row["owner_id"], row["id"], "title"))
                        content = cipher.decrypt_bytes(
                            stored_content, context=encryption_context(row["owner_id"], row["id"], "content"))
                        # ADR-084: the thumbnail is sealed like the file.
                        preview = (
                            cipher.decrypt_bytes(
                                stored_preview, context=encryption_context(row["owner_id"], row["id"], "preview"))
                            if stored_preview is not None else None
                        )
                    except (AuraError, ValueError):
                        report.failed_ids.append(f"{row['owner_id']}/{row['id']}")
                        continue
                    if stored_content.startswith(ENVELOPE_PREFIX.encode("ascii")) or stored_title.startswith(
                        ENVELOPE_PREFIX
                    ):
                        report.rotated += 1
                    else:
                        report.plaintext += 1
                    if dry_run:
                        continue
                    status = await conn.execute(
                        "UPDATE aura_generated_documents SET title = $1, content = $2, preview = $7 "
                        "WHERE id = $3 AND owner_id = $4 AND title = $5 AND content = $6 "
                        "AND preview IS NOT DISTINCT FROM $8",
                        cipher.encrypt(title, context=encryption_context(row["owner_id"], row["id"], "title")),
                        cipher.encrypt_bytes(
                            content, context=encryption_context(row["owner_id"], row["id"], "content")),
                        row["id"], row["owner_id"], stored_title, stored_content,
                        cipher.encrypt_bytes(
                            preview, context=encryption_context(row["owner_id"], row["id"], "preview"))
                        if preview is not None else None,
                        stored_preview,
                    )
                    if status.endswith(" 1"):
                        report.written += 1
                    else:
                        report.raced += 1
    return report


async def _reencrypt_subscriptions(
    pool: Any, cipher: Any, *, batch: int, dry_run: bool
) -> TableReport:
    """``aura_subscriptions.card_token`` and ``.customer_profile_id`` (SEC-002, revision 0053): the
    Fawry card on file, each bound to ``subscription:<workspace>:<column>``. A row is rewritten when
    either column is set and not sealed under the primary key."""
    from aura_core.adapters.field_crypto import ENVELOPE_PREFIX
    from aura_core.adapters.postgres_billing import SEALED_SUBSCRIPTION_COLUMNS, subscription_encryption_context
    from aura_core.domain.errors import AuraError

    report = TableReport("aura_subscriptions")
    current = f"{ENVELOPE_PREFIX}{cipher.primary_key_id}:%"
    card, profile = SEALED_SUBSCRIPTION_COLUMNS
    last = ""
    async with pool.acquire() as conn:
        if not await _table_exists(conn, "aura_subscriptions"):
            return report
        while True:
            rows = await conn.fetch(
                f"SELECT workspace_id, {card}, {profile} FROM aura_subscriptions "
                f"WHERE workspace_id > $1 AND ({card} NOT LIKE $2 OR {profile} NOT LIKE $2) "
                "ORDER BY workspace_id LIMIT $3",
                last, current, batch,
            )
            if not rows:
                break
            last = rows[-1]["workspace_id"]
            async with conn.transaction():
                for row in rows:
                    report.examined += 1
                    ws = row["workspace_id"]
                    stored = {c: row[c] for c in SEALED_SUBSCRIPTION_COLUMNS}
                    try:
                        opened = {
                            c: None if v is None else cipher.decrypt(v, context=subscription_encryption_context(ws, c))
                            for c, v in stored.items()
                        }
                    except AuraError:
                        report.failed_ids.append(ws)
                        continue
                    if any(cipher.is_encrypted(v) for v in stored.values()):
                        report.rotated += 1
                    else:
                        report.plaintext += 1
                    if dry_run:
                        continue
                    sealed = {
                        c: None if v is None else cipher.encrypt(v, context=subscription_encryption_context(ws, c))
                        for c, v in opened.items()
                    }
                    status = await conn.execute(
                        f"UPDATE aura_subscriptions SET {card} = $1, {profile} = $2 WHERE workspace_id = $3 "
                        f"AND {card} IS NOT DISTINCT FROM $4 AND {profile} IS NOT DISTINCT FROM $5",
                        sealed[card], sealed[profile], ws, stored[card], stored[profile],
                    )
                    if status.endswith(" 1"):
                        report.written += 1
                    else:
                        report.raced += 1
    return report


async def _reencrypt_connector_credentials(
    pool: Any, cipher: Any, *, batch: int, dry_run: bool
) -> TableReport:
    """``aura_connector_credentials.ciphertext`` -- connector and control-center secrets, sealed
    under ``AURA_SECRETS_ENCRYPTION_KEY`` (a different key set from the data keys)."""
    from aura_core.adapters.credential_vault import encryption_context
    from aura_core.adapters.field_crypto import ENVELOPE_PREFIX
    from aura_core.domain.errors import AuraError

    report = TableReport("aura_connector_credentials")
    current = f"{ENVELOPE_PREFIX}{cipher.primary_key_id}:%"
    last_ref = ""
    async with pool.acquire() as conn:
        if not await _table_exists(conn, "aura_connector_credentials"):
            return report
        while True:
            rows = await conn.fetch(
                "SELECT secret_ref, ciphertext FROM aura_connector_credentials "
                "WHERE secret_ref > $1 AND ciphertext NOT LIKE $2 ORDER BY secret_ref LIMIT $3",
                last_ref, current, batch,
            )
            if not rows:
                break
            last_ref = rows[-1]["secret_ref"]
            async with conn.transaction():
                for row in rows:
                    report.examined += 1
                    stored = row["ciphertext"]
                    context = encryption_context(row["secret_ref"])
                    try:
                        plaintext = cipher.decrypt(stored, context=context)
                    except AuraError:
                        report.failed_ids.append(row["secret_ref"])
                        continue
                    report.rotated += 1
                    if dry_run:
                        continue
                    status = await conn.execute(
                        "UPDATE aura_connector_credentials SET ciphertext = $1 "
                        "WHERE secret_ref = $2 AND ciphertext = $3",
                        cipher.encrypt(plaintext, context=context), row["secret_ref"], stored,
                    )
                    if status.endswith(" 1"):
                        report.written += 1
                    else:
                        report.raced += 1
    return report


async def _reencrypt_github_tokens(pool: Any, *, batch: int, dry_run: bool) -> TableReport:
    """``github_identities.access_token_enc`` / ``refresh_token_enc``: bare Fernet tokens
    (``secrets_crypto``), re-sealed under the first ``AURA_SECRETS_ENCRYPTION_KEY`` entry."""
    from aura_core.adapters.secrets_crypto import needs_rotation, rotate_secret
    from aura_core.domain.errors import AuraError

    report = TableReport("github_identities")
    last_id = None
    async with pool.acquire() as conn:
        if not await _table_exists(conn, "github_identities"):
            return report
        while True:
            rows = await conn.fetch(
                "SELECT id, access_token_enc, refresh_token_enc FROM github_identities "
                "WHERE ($1::uuid IS NULL OR id > $1) ORDER BY id LIMIT $2",
                last_id, batch,
            )
            if not rows:
                break
            last_id = rows[-1]["id"]
            async with conn.transaction():
                for row in rows:
                    report.examined += 1
                    try:
                        new_access = new_refresh = None
                        stale_access = needs_rotation(row["access_token_enc"])
                        stale_refresh = bool(row["refresh_token_enc"]) and needs_rotation(row["refresh_token_enc"])
                        if stale_access:
                            new_access = rotate_secret(row["access_token_enc"])
                        if stale_refresh:
                            new_refresh = rotate_secret(row["refresh_token_enc"])
                    except AuraError:
                        report.failed_ids.append(str(row["id"]))
                        continue
                    if not (stale_access or stale_refresh):
                        continue
                    report.rotated += 1
                    if dry_run:
                        continue
                    status = await conn.execute(
                        "UPDATE github_identities SET access_token_enc = COALESCE($1, access_token_enc), "
                        "refresh_token_enc = COALESCE($2, refresh_token_enc) "
                        "WHERE id = $3 AND access_token_enc = $4 AND refresh_token_enc IS NOT DISTINCT FROM $5",
                        new_access, new_refresh, row["id"], row["access_token_enc"], row["refresh_token_enc"],
                    )
                    if status.endswith(" 1"):
                        report.written += 1
                    else:
                        report.raced += 1
    return report


_DOCUMENT_BATCH = 5
DATA_TABLES = ("memories", "personal_os", "user_data_keys", "cloud_sessions", "generated_documents", "subscriptions")
SECRETS_TABLES = ("connector_credentials", "github_tokens")


async def run(*, dry_run: bool, batch: int, tables: str, database_url: str | None = None) -> int:
    from aura_core.adapters.credential_vault import SECRETS_KEYS_ENV
    from aura_core.adapters.field_crypto import FieldCipher
    from aura_core.adapters.postgres_store import PostgresPool
    from aura_core.config.settings import load_settings, secrets_encryption_keys
    from aura_core.container import build_field_cipher

    settings = load_settings(refresh=True, validate=False)
    wanted = {
        "all": DATA_TABLES + SECRETS_TABLES, "data": DATA_TABLES, "secrets": SECRETS_TABLES,
    }.get(tables, (tables,))
    want_data = [t for t in wanted if t in DATA_TABLES]
    want_secrets = [t for t in wanted if t in SECRETS_TABLES]

    cipher = None
    if want_data:
        cipher = build_field_cipher(settings)  # refuses in staging/production without a key
        if not cipher.enabled:
            print(
                json.dumps({"error": "AURA_DATA_ENCRYPTION_KEYS is not set; nothing to encrypt with"}),
                file=sys.stderr,
            )
            return 2
    secrets_cipher = None
    skipped: list[str] = []
    if want_secrets:
        keys = secrets_encryption_keys()
        if keys:
            secrets_cipher = FieldCipher(keys, setting=SECRETS_KEYS_ENV)
        elif tables in ("secrets", *SECRETS_TABLES):
            print(json.dumps({"error": f"{SECRETS_KEYS_ENV} is not set; nothing to encrypt with"}), file=sys.stderr)
            return 2
        else:
            skipped = want_secrets  # 'all' on a deployment that has no vault key: say so, don't fail

    pool = PostgresPool(database_url or settings.infrastructure.database_url, min_size=1, max_size=2)
    reports: list[TableReport] = []
    try:
        pg = await pool._get_pool()
        if "memories" in want_data:
            reports.append(await _reencrypt_memories(pg, cipher, batch=batch, dry_run=dry_run))
        if "personal_os" in want_data:
            reports.append(await _reencrypt_personal_os(pg, cipher, batch=batch, dry_run=dry_run))
        if "user_data_keys" in want_data:
            reports.append(await _rewrap_user_data_keys(pg, cipher, batch=batch, dry_run=dry_run))
        if "cloud_sessions" in want_data:
            reports.append(await _reencrypt_cloud_sessions(pg, cipher, batch=batch, dry_run=dry_run))
        if "generated_documents" in want_data:
            reports.append(await _reencrypt_generated_documents(pg, cipher, batch=batch, dry_run=dry_run))
        if "subscriptions" in want_data:
            reports.append(await _reencrypt_subscriptions(pg, cipher, batch=batch, dry_run=dry_run))
        if secrets_cipher is not None:
            if "connector_credentials" in want_secrets:
                reports.append(await _reencrypt_connector_credentials(pg, secrets_cipher, batch=batch, dry_run=dry_run))
            if "github_tokens" in want_secrets:
                reports.append(await _reencrypt_github_tokens(pg, batch=batch, dry_run=dry_run))
    finally:
        await pool.close()

    out: dict[str, Any] = {"dry_run": dry_run}
    if cipher is not None:
        out["primary_key_id"] = cipher.primary_key_id
        out["configured_key_ids"] = list(cipher.key_ids)
    if secrets_cipher is not None:
        out["secrets_primary_key_id"] = secrets_cipher.primary_key_id
        out["secrets_configured_key_ids"] = list(secrets_cipher.key_ids)
    if skipped:
        out["skipped_no_secrets_key"] = skipped
    out["tables"] = [r.as_dict() for r in reports]
    print(json.dumps(out, indent=2))
    return 1 if any(r.failed_ids for r in reports) else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--dry-run", action="store_true",
                        help="decrypt and count candidate rows, write nothing")
    parser.add_argument("--batch-size", type=int, default=500)
    parser.add_argument(
        "--tables", choices=("all", "data", "secrets", *DATA_TABLES, *SECRETS_TABLES), default="all",
        help="data = AURA_DATA_ENCRYPTION_KEYS tables; secrets = AURA_SECRETS_ENCRYPTION_KEY tables",
    )
    parser.add_argument("--database-url", default=None,
                        help="override AURA_DATABASE_URL (default: the configured one)")
    args = parser.parse_args(argv)
    if args.batch_size < 1:
        parser.error("--batch-size must be positive")

    from infrastructure.secret_hydration import hydrate_secrets_from_files

    hydrate_secrets_from_files()
    return asyncio.run(run(
        dry_run=args.dry_run, batch=args.batch_size, tables=args.tables,
        database_url=args.database_url,
    ))


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        raise SystemExit(130) from None
