"""The "no server errors" check, minus answers that say a feature is not set up here.

The built-in check fails every 5xx. AURA answers 503 on purpose when an optional integration is
not configured, which the test stack does not do for billing, voice, vision or GitHub. Excluding
those paths would stop fuzzing them (and ``/chat``, which returns one of these only for images),
so each known answer is recognised by its body instead. Anything else at 5xx fails, including a
503 with any other error: that is how a NUL byte and an oversized offset were caught.
"""

from __future__ import annotations

import schemathesis

#: ``error`` codes that always mean "not available on this deployment".
NOT_CONFIGURED = {"billing_unavailable", "password_change_unavailable", "completion_unavailable"}
#: Optional engines the test stack does not carry.
ABSENT_DEPENDENCIES = {"vision", "faster-whisper"}


def expected_unavailable(status: int, body: object) -> bool:
    if status != 503 or not isinstance(body, dict):
        return False
    error = body.get("error")
    if error in NOT_CONFIGURED:
        return True
    if error == "analysis_unavailable":  # the echo provider cannot produce the JSON it asks for
        return body.get("reason") == "unparseable_output"
    if error == "dependency_unavailable":
        details = body.get("details")
        return isinstance(details, dict) and details.get("dependency") in ABSENT_DEPENDENCIES
    detail = body.get("detail")
    return isinstance(detail, str) and detail.startswith("GitHub OAuth is not configured")


@schemathesis.check
def unexpected_server_error(ctx, response, case) -> None:
    if response.status_code < 500:
        return
    try:
        body = response.json()
    except ValueError:
        body = None
    if not expected_unavailable(response.status_code, body):
        raise AssertionError(f"server error {response.status_code}: {response.text[:200]}")
