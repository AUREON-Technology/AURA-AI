"""Column exposure: which discovered columns a generated tool may show (adaptation upgrade, tier 1).

A connected system's tables hold more than a chat agent should ever read back: password hashes,
API keys, national ID numbers, salaries. The factories used to project every column of an entity
(up to ``MAX_COLUMNS``), so a ``users`` table became a lookup tool that returned its password hash.

This module classifies each ATTRIBUTE from its own identifier and the semantic type normalisation
gave it -- structure only, never a row value -- into one of three classes:

``secret``
    Credentials and identity numbers. Never projected, filtered on or searched, whatever the
    approver allows: a tool that can return a password hash is never the right tool.
``personal``
    Contact, location, money and health details about a person. Hidden unless the compile call
    names the entity in ``allow_personal`` (the Super Admin's per-table choice on the review
    screen), and then shown like any other column.
``normal``
    Everything else.

The classification is deterministic and name-based (ADR-026: deterministic first). It errs
towards hiding: a false "personal" costs one tick on the review screen, a false "normal" leaks.
It deliberately does not treat names (``first_name``) as personal: a record lookup that cannot say
whose record it is would be useless, and names are what the rest of the row is about.
"""

from __future__ import annotations

import re
from enum import Enum
from typing import Collection

from ..domain.ausm import AusmElement

__all__ = ["Exposure", "classify", "ExposurePolicy"]


class Exposure(str, Enum):
    SECRET = "secret"
    PERSONAL = "personal"
    NORMAL = "normal"


#: Single words that mark a column as a secret wherever they appear in its name.
_SECRET_WORDS = frozenset({
    "password", "passwd", "pwd", "passcode", "passphrase", "secret", "token", "salt", "otp", "totp",
    "mfa", "pin", "cvv", "cvc", "credential", "credentials", "apikey", "privatekey", "ssn",
    "passport", "hash", "hashed", "nonce",
})
#: Multi-word names (joined with "_" after splitting) that mark a secret.
_SECRET_PHRASES = (
    "api_key", "private_key", "access_key", "secret_key", "signing_key", "encryption_key",
    "session_key", "refresh_token", "access_token", "auth_token", "card_number", "card_no",
    "national_id", "national_number", "id_number", "tax_id", "social_security", "security_answer",
    "recovery_code", "two_factor",
)
_PERSONAL_WORDS = frozenset({
    "email", "mail", "phone", "mobile", "tel", "telephone", "fax", "whatsapp", "address", "street",
    "zip", "zipcode", "postcode", "postal", "dob", "birthday", "birthdate", "salary", "wage", "wages",
    "income", "iban", "bic", "swift", "latitude", "longitude", "lat", "lng",
    "gender", "religion", "ethnicity", "nationality", "diagnosis", "medical", "health",
    "allergy", "allergies", "disability", "ip",
})
_PERSONAL_PHRASES = (
    "date_of_birth", "birth_date", "account_number", "bank_account", "ip_address", "home_address",
    "marital_status", "blood_type",
)
_PERSONAL_SEMANTICS = frozenset({"email", "phone"})


def _words(identifier: str) -> list[str]:
    text = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", identifier)
    return [w for w in re.split(r"[^a-z0-9]+", text.lower()) if w]


def classify(identifier: str, semantic_type: str | None = None) -> Exposure:
    """The exposure class of one column, from its identifier and semantic type."""
    words = _words(identifier)
    joined = "_".join(words)
    padded = f"_{joined}_"
    if any(w in _SECRET_WORDS for w in words) or any(f"_{p}_" in padded for p in _SECRET_PHRASES):
        return Exposure.SECRET
    if (semantic_type in _PERSONAL_SEMANTICS or any(w in _PERSONAL_WORDS for w in words)
            or any(f"_{p}_" in padded for p in _PERSONAL_PHRASES)):
        return Exposure.PERSONAL
    return Exposure.NORMAL


class ExposurePolicy:
    """Which attributes a compile may show: secrets never; personal ones only on allowed entities."""

    __slots__ = ("_allow_personal",)

    def __init__(self, allow_personal: Collection[str] = ()) -> None:
        self._allow_personal = frozenset(allow_personal)

    @property
    def allow_personal(self) -> frozenset[str]:
        return self._allow_personal

    def exposure(self, attribute: AusmElement) -> Exposure:
        identifier = attribute.properties.get("identifier")
        name = identifier if isinstance(identifier, str) else attribute.locator
        semantic = attribute.properties.get("semantic_type")
        return classify(name, semantic if isinstance(semantic, str) else None)

    def hidden_reason(self, attribute: AusmElement) -> str | None:
        """``secret_column``, ``personal_column`` or ``None`` when the attribute may be shown."""
        exposure = self.exposure(attribute)
        if exposure is Exposure.SECRET:
            return "secret_column"
        if exposure is Exposure.PERSONAL and attribute.parent not in self._allow_personal:
            return "personal_column"
        return None
