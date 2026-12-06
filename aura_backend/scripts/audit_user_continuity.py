"""Read-only check: would a returning customer land in a new, empty account? (audit W-06)

Every existing person's data is stored under ``users.auth_subject`` -- before Firebase, their Google
``sub``. A Firebase sign-in resolves to the Firebase **uid**; ``services.security.canonical_subject``
falls back to the token's Google ``sub`` only when the uid has no account of its own. This script
compares the two sides and reports who is at risk, **before** existing customers are invited to the
web app. It changes nothing: the database is read in a ``READ ONLY`` transaction and Firebase is only
listed.

    python scripts/audit_user_continuity.py                  # database only (no Firebase credentials)
    python scripts/audit_user_continuity.py --firebase       # also compare against Firebase

Credentials come from the environment only: ``AURA_DATABASE_URL`` (a ``postgresql://`` DSN) and, for
``--firebase``, ``FIREBASE_CREDENTIALS_JSON`` or ``GOOGLE_APPLICATION_CREDENTIALS``. Nothing secret
is printed; addresses are always masked. Exit status: 0 nothing needs action,
2 at least one ``HIGH`` finding (do not invite that person yet), 1 error.
See ``docs/deployment/customer-sign-in.md`` ("Before inviting existing customers").
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import re
import sys
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from aura_core.domain.identifiers import is_reserved_principal  # noqa: E402

PLACEHOLDER_EMAIL_SUFFIX = "@unknown.local"
_PERSON_SUBJECT = re.compile(r"^[A-Za-z0-9]{6,128}$")  # same rule as import_users_to_firebase.py

HIGH, MEDIUM, INFO = "HIGH", "MEDIUM", "INFO"


@dataclass(frozen=True)
class Finding:
    severity: str
    code: str
    subject: str
    detail: str


def _norm(email: str | None) -> str | None:
    value = (email or "").strip().lower()
    return value or None


def mask_email(email: str | None) -> str:
    value = _norm(email)
    if not value or "@" not in value:
        return "-"
    local, domain = value.rsplit("@", 1)
    return f"{local[:1]}***@{domain}"


def analyze(db_users: Iterable[dict], firebase_users: Iterable[dict] | None = None) -> list[Finding]:
    """Pure comparison. ``db_users``: rows with ``auth_subject`` and ``email``. ``firebase_users``
    (None = not checked): dicts with ``uid``, ``email``, ``email_verified`` and ``google_uids``
    (the ``google.com`` provider ids). Returns findings, most severe first."""
    rows = [dict(r) for r in db_users]
    findings: list[Finding] = []
    subjects = {str(r.get("auth_subject") or "") for r in rows}

    by_email: dict[str, list[str]] = defaultdict(list)
    for r in rows:
        email, subject = _norm(r.get("email")), str(r.get("auth_subject") or "")
        if email and email.endswith(PLACEHOLDER_EMAIL_SUFFIX):
            findings.append(Finding(INFO, "placeholder-email", subject, "row has an @unknown.local stand-in email"))
        elif email:
            by_email[email].append(subject)
    for email, group in by_email.items():
        if len(group) > 1:
            findings.append(Finding(HIGH, "duplicate-email", ",".join(sorted(group)),
                                    f"{len(group)} accounts share one address ({mask_email(email)}): a person already has "
                                    "two accounts, or two people share an address. Never merged automatically."))

    if firebase_users is not None:
        fb = list(firebase_users)
        fb_by_uid = {str(u["uid"]): u for u in fb}
        fb_by_email: dict[str, list[dict]] = defaultdict(list)
        fb_by_google: dict[str, list[dict]] = defaultdict(list)
        for u in fb:
            if _norm(u.get("email")):
                fb_by_email[_norm(u["email"])].append(u)
            for g in u.get("google_uids") or []:
                fb_by_google[str(g)].append(u)
        for r in rows:
            subject = str(r.get("auth_subject") or "")
            if not subject or is_reserved_principal(subject) or not _PERSON_SUBJECT.match(subject):
                continue
            if subject in fb_by_uid:
                continue  # Firebase uid == stored subject: the sign-in lands on this account
            email = _norm(r.get("email"))
            others = {str(u["uid"]): u for u in fb_by_google.get(subject, [])}
            if email and not email.endswith(PLACEHOLDER_EMAIL_SUFFIX):
                others.update({str(u["uid"]): u for u in fb_by_email.get(email, [])})
            if not others:
                findings.append(Finding(MEDIUM, "not-in-firebase", subject,
                                        "no Firebase user with this uid: run import_users_to_firebase.py --apply "
                                        "(until then a web sign-in only finds this account through its Google identity)"))
                continue
            for uid, u in sorted(others.items()):
                if uid in subjects:
                    findings.append(Finding(HIGH, "split-account", subject,
                                            f"Firebase uid {uid} also has its own AURA account (a second, separate one) "
                                            f"for {mask_email(email)}"))
                else:
                    verified = "verified" if u.get("email_verified") else "UNVERIFIED"
                    findings.append(Finding(HIGH, "uid-differs-from-subject", subject,
                                            f"Firebase user {uid} ({verified} email) matches this person by "
                                            f"{'Google identity' if subject in (u.get('google_uids') or []) else 'email'} but has a "
                                            "different uid: their next sign-in is a new, empty account unless the Google identity "
                                            "rescue applies. Resolve before inviting."))
    order = {HIGH: 0, MEDIUM: 1, INFO: 2}
    return sorted(findings, key=lambda f: (order[f.severity], f.code, f.subject))


async def _load_users(database_url: str) -> list[dict]:
    import asyncpg

    conn = await asyncpg.connect(database_url)
    try:
        async with conn.transaction(readonly=True):
            rows = await conn.fetch("SELECT auth_subject, email FROM users ORDER BY created_at, auth_subject")
    finally:
        await conn.close()
    return [dict(r) for r in rows]


def _load_firebase_users() -> list[dict]:
    import firebase_admin
    from firebase_admin import auth, credentials

    raw = os.environ.get("FIREBASE_CREDENTIALS_JSON", "").strip()
    cred = credentials.Certificate(json.loads(raw)) if raw else credentials.ApplicationDefault()
    app = firebase_admin.initialize_app(cred, name="aura-continuity-audit")
    out = []
    for u in auth.list_users(app=app).iterate_all():  # list only; no write call exists in this script
        out.append({
            "uid": u.uid, "email": u.email, "email_verified": bool(u.email_verified),
            "google_uids": [p.uid for p in u.provider_data if p.provider_id == "google.com"],
        })
    return out


def render(findings: list[Finding], total_users: int, firebase_checked: bool) -> str:
    counts = {s: sum(f.severity == s for f in findings) for s in (HIGH, MEDIUM, INFO)}
    lines = [f"users in database: {total_users}",
             f"firebase compared: {'yes' if firebase_checked else 'NO (database-only checks; re-run with --firebase)'}",
             f"findings: {counts[HIGH]} HIGH, {counts[MEDIUM]} MEDIUM, {counts[INFO]} INFO"]
    lines += [f"  [{f.severity}] {f.code}: {f.subject}: {f.detail}" for f in findings]
    lines.append("RESULT: do not invite existing customers until every HIGH is resolved." if counts[HIGH]
                 else "RESULT: no HIGH finding. This is not proof; see docs/deployment/customer-sign-in.md.")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--firebase", action="store_true", help="also compare against Firebase (read-only listing)")
    args = parser.parse_args(argv)
    url = os.environ.get("AURA_DATABASE_URL", "").replace("postgresql+asyncpg://", "postgresql://", 1)
    if not url:
        print("AURA_DATABASE_URL is required (environment only).", file=sys.stderr)
        return 1
    try:
        users = asyncio.run(_load_users(url))
        firebase = _load_firebase_users() if args.firebase else None
    except Exception as exc:  # noqa: BLE001 - never echo the DSN or key material
        print(f"error: {type(exc).__name__}", file=sys.stderr)
        return 1
    findings = analyze(users, firebase)
    print(render(findings, len(users), firebase is not None))
    return 2 if any(f.severity == HIGH for f in findings) else 0


if __name__ == "__main__":
    raise SystemExit(main())
