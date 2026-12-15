#!/usr/bin/env python3
"""Restore-and-decrypt drill for ``AURA_DATA_ENCRYPTION_KEYS`` escrow (KAN-228).

A Postgres backup holds ciphertext: memories, legacy personal-OS rows, every user's wrapped data
key (and so every synced ``*_enc`` row), cloud-session payloads, generated documents and stored
card tokens. The keys that open it are deliberately **not** in the backup (``backup.sh`` leaves
``secrets/`` and ``.env`` out), so a backup restored without them is a pile of unreadable rows.
This drill proves the escrow works: it restores a backup into a clean database and decrypts
using **only the escrowed key file**.

What it does (all on throwaway databases on the server ``--admin-url`` names; production is never
touched)::

    1. create + migrate a source database, seal a memory and a synced personal-OS task under a
       rotated key list (new key first, old key second), write the key list to the escrow file
    2. pg_dump (custom format), verify it, pg_restore into a second, empty database
    3. in a clean-room subprocess (``python -I``, environment scrubbed, keys read from the escrow
       file alone) read both rows back and compare their plaintext with what was sealed
    4. negative controls: no key and a wrong key must both fail to decrypt, and a key list that
       dropped the *old* key must fail on the row still sealed under it (why old keys are kept
       until ``reencrypt_fields.py`` reports nothing left)

Usage::

    python scripts/key_escrow_drill.py --admin-url postgresql://postgres:pw@localhost:5432/postgres \\
        [--report docs/reports/key-escrow-drill.md]

``--escrow-file`` restores from a real escrow copy instead of generating a throwaway one (the
seeded rows are then sealed with a fresh key and the drill only checks the file parses). Exit
status 0 on a passing drill, 1 on any failed check, 2 on setup errors.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

OWNER = "escrow-drill-user"
MEMORY_TEXT = "The drill user's favourite number is 4172 and their GP is Dr. Okafor."
TASK_TITLE = "Collect the prescription for the drill user"


def parse_escrow(text: str) -> list[str]:
    """The key list in an escrow file: comma/whitespace separated, newest first, ``#`` comments
    ignored. The same grammar as ``AURA_DATA_ENCRYPTION_KEYS`` so a file is a copy of the setting."""
    lines = [line.split("#", 1)[0] for line in text.splitlines()]
    return [part for part in re.split(r"[\s,]+", " ".join(lines).strip()) if part]


def _with_database(url: str, name: str) -> str:
    return urlunsplit(urlsplit(url)._replace(path=f"/{name}"))


def _alembic_url(url: str) -> str:
    return url.replace("postgresql://", "postgresql+asyncpg://", 1)


async def _admin(url: str, *statements: str) -> None:
    import asyncpg

    conn = await asyncpg.connect(url)
    try:
        for statement in statements:
            await conn.execute(statement)
    finally:
        await conn.close()


def _migrate(url: str) -> None:
    env = {**os.environ, "DATABASE_URL": _alembic_url(url), "AURA_DATABASE_URL": _alembic_url(url)}
    result = subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], cwd=BACKEND,
                            env=env, capture_output=True, text=True, timeout=600)
    if result.returncode != 0:
        raise RuntimeError(f"alembic upgrade failed:\n{result.stderr[-2000:]}")


async def seed(url: str, keys: list[str]) -> dict[str, str]:
    """Seal a memory under the *older* key, rotate, then seal a personal-OS task under the newer."""
    from aura_core.adapters.field_crypto import FieldCipher
    from aura_core.adapters.postgres_store import PostgresMemoryStore
    from aura_core.adapters.postgres_synced_personal_os import PostgresSyncedPersonalOsStore
    from aura_core.adapters.postgres_user_data_keys import PostgresUserDataKeyStore
    from aura_core.domain.identifiers import MemoryId, PersonalOsRecordId, UserId
    from aura_core.domain.memory import MemoryKind, MemoryRecord, Provenance
    from aura_core.domain.personal_os import PersonalOsRecord, RecordKind

    old_only, rotated = FieldCipher(keys[-1:]), FieldCipher(keys)
    owner = UserId(OWNER)
    memory = MemoryRecord(
        id=MemoryId.new(), kind=MemoryKind.SEMANTIC, owner_id=owner, content=MEMORY_TEXT,
        provenance=Provenance(source="key-escrow-drill"), subject="drill",
    )
    memories = PostgresMemoryStore(url, cipher=old_only)
    await memories.put(memory)                                            # sealed under the OLD key
    await memories.close()
    now = datetime.now(timezone.utc)
    task = PersonalOsRecord(
        id=PersonalOsRecordId(str(uuid.uuid4())), owner_id=owner, kind=RecordKind.TASK,
        fields={"title": TASK_TITLE}, created_at=now, updated_at=now,
    )
    wrapped = PostgresUserDataKeyStore(url, cipher=rotated)               # data key wrapped by the NEW key
    synced = PostgresSyncedPersonalOsStore(url, keys=wrapped)
    await synced.put(task)
    await synced._pool.close()
    await wrapped._pool.close()
    return {"memory_id": memory.id.value, "task_id": task.id.value}


async def read_back(url: str, keys: list[str], ids: dict[str, str]) -> dict[str, str]:
    """Decrypt the two rows with exactly ``keys`` (the clean-room half; also the negative controls)."""
    from aura_core.adapters.field_crypto import FieldCipher
    from aura_core.adapters.postgres_store import PostgresMemoryStore
    from aura_core.adapters.postgres_synced_personal_os import PostgresSyncedPersonalOsStore
    from aura_core.adapters.postgres_user_data_keys import PostgresUserDataKeyStore
    from aura_core.domain.identifiers import MemoryId, UserId
    from aura_core.domain.personal_os import RecordKind

    cipher = FieldCipher(keys)
    store = PostgresMemoryStore(url, cipher=cipher)
    wrapped = PostgresUserDataKeyStore(url, cipher=cipher)
    synced = PostgresSyncedPersonalOsStore(url, keys=wrapped)
    try:
        return await _read_rows(store, synced, ids)
    finally:
        await store.close()
        await synced._pool.close()
        await wrapped._pool.close()


async def _read_rows(store, synced, ids: dict[str, str]) -> dict[str, str]:
    from aura_core.domain.identifiers import MemoryId, UserId
    from aura_core.domain.personal_os import RecordKind

    memory = await store.get(MemoryId(ids["memory_id"]))
    if memory is None:
        raise LookupError("the memory row is missing from the restored database")
    out = {"memory": memory.content}
    tasks = await synced.list_for_owner(UserId(OWNER), kind=RecordKind.TASK)
    if not tasks:
        raise LookupError("the personal-OS task is missing from the restored database")
    out["task"] = str(tasks[0].fields.get("title"))
    return out


def _dump_and_restore(src: str, dst: str, workdir: Path) -> dict[str, float]:
    dump = workdir / "backup.dump"
    started = time.perf_counter()
    subprocess.run(["pg_dump", "--format=custom", "--compress=6", f"--file={dump}", src], check=True,
                   capture_output=True)
    dumped = time.perf_counter()
    listing = subprocess.run(["pg_restore", "--list", str(dump)], check=True, capture_output=True, text=True)
    if "TABLE DATA" not in listing.stdout:
        raise RuntimeError("the dump lists no table data")
    subprocess.run(["pg_restore", "--no-owner", "--exit-on-error", f"--dbname={dst}", str(dump)],
                   check=True, capture_output=True)
    done = time.perf_counter()
    return {"dump_s": round(dumped - started, 2), "restore_s": round(done - dumped, 2),
            "dump_bytes": float(dump.stat().st_size)}


def _clean_room(url: str, escrow_file: Path, ids: dict[str, str]) -> subprocess.CompletedProcess:
    """A fresh interpreter (``-I``: no user site, no PYTHONPATH) with a scrubbed environment: the only
    way it can learn a key is the escrow file."""
    env = {"PATH": os.environ.get("PATH", ""), "HOME": tempfile.gettempdir(), "PYTHONHASHSEED": "0"}
    return subprocess.run(
        [sys.executable, "-I", str(Path(__file__).resolve()), "--read", "--database-url", url,
         "--escrow-file", str(escrow_file), "--ids", json.dumps(ids)],
        cwd=BACKEND, env=env, capture_output=True, text=True, timeout=300,
    )


def _read_main(args: argparse.Namespace) -> int:
    keys = parse_escrow(Path(args.escrow_file).read_text(encoding="utf-8"))
    try:
        values = asyncio.run(read_back(args.database_url, keys, json.loads(args.ids)))
    except Exception as exc:  # noqa: BLE001 - the parent classifies by exit status
        print(f"{type(exc).__name__}: {str(exc)[:200]}", file=sys.stderr)
        return 3
    print(json.dumps(values))
    return 0


async def drill(admin_url: str, escrow_file: Path | None, report: Path | None) -> int:
    from cryptography.fernet import Fernet

    suffix = uuid.uuid4().hex[:8]
    src_name, dst_name = f"escrow_src_{suffix}", f"escrow_dst_{suffix}"
    checks: list[tuple[str, bool, str]] = []
    timings: dict[str, float] = {}
    workdir = Path(tempfile.mkdtemp(prefix="escrow-drill-"))
    started = time.perf_counter()
    try:
        old_key, new_key = Fernet.generate_key().decode(), Fernet.generate_key().decode()
        keys = [new_key, old_key]                                  # newest first, as in production
        escrow = workdir / "escrow.keys"
        escrow.write_text("# AURA_DATA_ENCRYPTION_KEYS, newest first\n" + ",".join(keys) + "\n")
        escrow.chmod(0o600)
        if escrow_file is not None:
            checks.append(("supplied escrow file parses to at least one key",
                           len(parse_escrow(escrow_file.read_text(encoding="utf-8"))) >= 1, str(escrow_file)))

        await _admin(admin_url, f'CREATE DATABASE "{src_name}"', f'CREATE DATABASE "{dst_name}"')
        src, dst = _with_database(admin_url, src_name), _with_database(admin_url, dst_name)
        _migrate(src)
        ids = await seed(src, keys)
        timings.update(_dump_and_restore(src, dst, workdir))

        # The ciphertext really is ciphertext in the backup.
        import asyncpg

        conn = await asyncpg.connect(dst)
        try:
            stored = await conn.fetchval("SELECT content FROM aura_memories WHERE id = $1", ids["memory_id"])
        finally:
            await conn.close()
        checks.append(("memory is ciphertext in the restored database",
                       str(stored).startswith("aura-enc:v1:") and MEMORY_TEXT not in str(stored), ""))

        t0 = time.perf_counter()
        good = _clean_room(dst, escrow, ids)
        timings["clean_room_read_s"] = round(time.perf_counter() - t0, 2)
        values = json.loads(good.stdout) if good.returncode == 0 else {}
        checks.append(("clean room decrypts the memory with only the escrow file",
                       values.get("memory") == MEMORY_TEXT, good.stderr.strip()[-160:]))
        checks.append(("clean room decrypts the synced personal-OS task with only the escrow file",
                       values.get("task") == TASK_TITLE, good.stderr.strip()[-160:]))

        for label, content in (
            ("no key", ""),
            ("a wrong key", Fernet.generate_key().decode()),
            ("the old key dropped (row still sealed under it)", new_key),
        ):
            bad = workdir / "bad.keys"
            bad.write_text(content)
            result = _clean_room(dst, bad, ids)
            leaked = MEMORY_TEXT in result.stdout
            checks.append((f"negative control: {label} cannot read the memory",
                           result.returncode != 0 and not leaked, result.stderr.strip()[-120:]))
        timings["total_s"] = round(time.perf_counter() - started, 2)
    except Exception as exc:  # noqa: BLE001
        print(f"drill setup failed: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2
    finally:
        await _admin(admin_url, f'DROP DATABASE IF EXISTS "{src_name}" WITH (FORCE)',
                      f'DROP DATABASE IF EXISTS "{dst_name}" WITH (FORCE)')
        shutil.rmtree(workdir, ignore_errors=True)

    passed = all(ok for _, ok, _ in checks)
    lines = [f"# Key escrow restore drill - {datetime.now(timezone.utc):%Y-%m-%d}", "",
             f"Result: **{'PASS' if passed else 'FAIL'}** (throwaway databases `{src_name}` -> `{dst_name}`)", "",
             "| Check | Result |", "|---|---|"]
    lines += [f"| {name} | {'pass' if ok else 'FAIL ' + detail} |" for name, ok, detail in checks]
    lines += ["", "Timings (seconds / bytes): `" + json.dumps(timings) + "`", "",
              "Keys were generated for the drill and discarded with it; no content is printed."]
    text = "\n".join(lines) + "\n"
    print(text)
    if report is not None:
        report.parent.mkdir(parents=True, exist_ok=True)
        report.write_text(text, encoding="utf-8")
    return 0 if passed else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--admin-url", help="superuser DSN of a server where throwaway databases may be created")
    parser.add_argument("--escrow-file", help="a real escrow copy to validate (drill) or read with (--read)")
    parser.add_argument("--report", help="write the markdown report here")
    parser.add_argument("--read", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--database-url", help=argparse.SUPPRESS)
    parser.add_argument("--ids", help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    if args.read:
        return _read_main(args)
    if not args.admin_url:
        parser.error("--admin-url is required")
    return asyncio.run(drill(args.admin_url, Path(args.escrow_file) if args.escrow_file else None,
                             Path(args.report) if args.report else None))


if __name__ == "__main__":
    raise SystemExit(main())
