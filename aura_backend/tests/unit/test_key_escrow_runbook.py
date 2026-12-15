"""KAN-228: the key-escrow runbook stays true.

Two failures this prevents: a new module starts sealing data with ``FieldCipher`` and nobody adds it
to the runbook's inventory (so a restore drill never checks it), and the runbook loses the facts an
operator needs on the worst day (where the keys are, who owns them, how long old ones are kept).
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[2]
RUNBOOK = (BACKEND.parent / "docs" / "production" / "DISASTER_RECOVERY.md").read_text(encoding="utf-8")
BACKUPS = (BACKEND.parent / "docs" / "deployment" / "backups.md").read_text(encoding="utf-8")


def _users_of_field_cipher() -> set[str]:
    found = set()
    for path in (BACKEND / "aura_core").rglob("*.py"):
        if path.name in {"field_crypto.py", "__init__.py"}:
            continue
        text = path.read_text(encoding="utf-8")
        if re.search(r"^\s*from\s+\.+(?:adapters\.)?field_crypto\s+import|import\s+.*FieldCipher", text, re.M) \
                or "FieldCipher(" in text or "_field_cipher()" in text:
            found.add(path.name)
    return found


def test_every_module_that_seals_data_is_in_the_runbook_inventory() -> None:
    # container.py only builds the cipher and hands it on; the stores it hands it to are the users.
    missing = sorted(
        name for name in _users_of_field_cipher() - {"container.py"} if name not in RUNBOOK
    )
    assert not missing, (
        f"modules that use FieldCipher but are not in docs/production/DISASTER_RECOVERY.md 6.1: {missing}. "
        "Add the table they seal, and make sure scripts/reencrypt_fields.py covers it (or say why not)."
    )


def test_the_runbook_names_escrow_location_owner_and_retention() -> None:
    section = RUNBOOK.split("## 6. Encryption keys", 1)[1]
    for phrase in ("AURA_DATA_ENCRYPTION_KEYS", "AURA_SECRETS_ENCRYPTION_KEY", "Where", "Owner",
                   "deputy", "How many old keys to retain", "BACKUP_RETENTION_DAYS",
                   "key_escrow_drill.py", "Independent of the database", "Never"):
        assert phrase in section, f"the key-escrow runbook no longer says: {phrase!r}"
    assert "DISASTER_RECOVERY.md" in BACKUPS and "key_escrow_drill" in BACKUPS


def test_the_reencrypt_script_covers_every_sealed_table_in_the_inventory() -> None:
    script = (BACKEND / "scripts" / "reencrypt_fields.py").read_text(encoding="utf-8")
    for table in ("aura_memories", "aura_personal_os_records", "aura_user_data_keys",
                  "aura_cloud_sessions", "aura_generated_documents", "aura_subscriptions",
                  "aura_connector_credentials"):
        assert table in script, f"reencrypt_fields.py no longer covers {table}"
        assert table in RUNBOOK, f"the runbook inventory is missing {table}"


def test_the_escrow_file_grammar_is_the_settings_grammar() -> None:
    sys.path.insert(0, str(BACKEND / "scripts"))
    import key_escrow_drill

    text = "# AURA_DATA_ENCRYPTION_KEYS, newest first\nKEYNEW,KEYOLD   # previous\n"
    assert key_escrow_drill.parse_escrow(text) == ["KEYNEW", "KEYOLD"]
    assert key_escrow_drill.parse_escrow("") == []
