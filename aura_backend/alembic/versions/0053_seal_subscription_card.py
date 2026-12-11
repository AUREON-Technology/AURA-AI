"""seal the card on file: encrypt aura_subscriptions.card_token and .customer_profile_id (SEC-002)

Revision ID: 0053
Revises: 0052
Create Date: 2026-12-11

A data migration: the schema is unchanged. ``card_token`` (the Fawry saved-card token used for
renewals) and ``customer_profile_id`` were stored in plain text since 0025 (module-readiness review
2026-12-11, F-11). From this revision ``PostgresSubscriptionStore`` seals both with the shared
``FieldCipher`` (ADR-073's envelope, ``AURA_DATA_ENCRYPTION_KEYS``), bound to
``subscription:<workspace>:<column>``. This revision seals the rows written before it.

* **Upgrade** seals every value that is not already an envelope, with the primary data key. With no
  data key configured (local/dev/test: the store is a passthrough there too) there is nothing to
  seal with, and it changes nothing; staging and production refuse to start without a key.
* **Downgrade** opens every envelope back to plain text, which is what 0052's code reads. It needs
  the same keys; an envelope it cannot open stops the downgrade rather than being left behind.

Rows still sealed under a retired key are rotated by ``scripts/reencrypt_fields.py``
(``--tables subscriptions``), not here.
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0053"
down_revision: Union[str, None] = "0052"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_ENVELOPE = "aura-enc:v1:%"


def _cipher():
    from aura_core.adapters.field_crypto import FieldCipher
    from aura_core.config.settings import data_encryption_keys

    return FieldCipher(data_encryption_keys())


def _rows(bind, *, sealed: bool):
    from aura_core.adapters.postgres_billing import SEALED_SUBSCRIPTION_COLUMNS

    test = "LIKE" if sealed else "NOT LIKE"
    where = " OR ".join(f"{c} {test} :envelope" for c in SEALED_SUBSCRIPTION_COLUMNS)
    columns = ", ".join(SEALED_SUBSCRIPTION_COLUMNS)
    return bind.execute(
        sa.text(f"SELECT workspace_id, {columns} FROM aura_subscriptions WHERE {where} ORDER BY workspace_id"),
        {"envelope": _ENVELOPE},
    ).mappings().all()


def _rewrite(convert: str) -> None:
    from aura_core.adapters.postgres_billing import SEALED_SUBSCRIPTION_COLUMNS, subscription_encryption_context

    bind = op.get_bind()
    sealing = convert == "seal"
    cipher = _cipher()
    if sealing and not cipher.enabled:
        return  # no data key: the store keeps plain text here too
    for row in _rows(bind, sealed=not sealing):
        values = {}
        for column in SEALED_SUBSCRIPTION_COLUMNS:
            value = row[column]
            if value is None:
                values[column] = None
                continue
            context = subscription_encryption_context(row["workspace_id"], column)
            if sealing:
                values[column] = value if cipher.is_encrypted(value) else cipher.encrypt(value, context=context)
            else:
                values[column] = cipher.decrypt(value, context=context)
        assignments = ", ".join(f"{c} = :{c}" for c in SEALED_SUBSCRIPTION_COLUMNS)
        bind.execute(
            sa.text(f"UPDATE aura_subscriptions SET {assignments} WHERE workspace_id = :workspace_id"),
            {**values, "workspace_id": row["workspace_id"]},
        )


def upgrade() -> None:
    _rewrite("seal")


def downgrade() -> None:
    _rewrite("open")
