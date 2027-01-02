"""Reading an uploaded file without ever holding more than its limit (KAN-234).

``await file.read()`` returns the whole file, and every upload route checked its size *after* that, so
the check protected nothing: a body twice the limit was already in memory by the time it was refused.
Starlette has already spooled the multipart body to a temporary file (memory up to 1 MiB, then disk),
and ``PayloadSizeLimitMiddleware`` counts the bytes that arrive and answers 413 before the route runs
when it is mounted. This is the route's own guard, for the case where it is not (a test app, a
future mount, a limit lower than the middleware's): it reads in chunks and stops at the first byte
past the limit, so at most ``limit`` plus one chunk is ever in memory, whatever the file's size.
"""

from __future__ import annotations

from typing import Any

from ..domain.errors import PayloadTooLargeError

__all__ = ["READ_CHUNK_BYTES", "daily_listening_s", "read_upload"]

#: Bytes asked of the spooled file at a time. Small enough that a refusal holds little, large enough
#: that a 25 MB upload is a few hundred reads.
READ_CHUNK_BYTES = 64 * 1024


async def read_upload(file: Any, limit: int, *, reason: str = "upload_too_large") -> bytes:
    """The whole of ``file`` if it is at most ``limit`` bytes; :class:`PayloadTooLargeError` (413) at the
    first byte beyond. Never reads past ``limit`` + one chunk."""
    known = getattr(file, "size", None)
    if isinstance(known, int) and known > limit:
        # The size of the spooled file is known without reading any of it.
        raise PayloadTooLargeError("the uploaded file is larger than the limit",
                                   details={"limit_bytes": limit, "reason": reason})
    received = bytearray()
    while True:
        chunk = await file.read(READ_CHUNK_BYTES)
        if not chunk:
            return bytes(received)
        received += chunk
        if len(received) > limit:
            raise PayloadTooLargeError("the uploaded file is larger than the limit",
                                       details={"limit_bytes": limit, "reason": reason})


async def daily_listening_s(container: Any, caller: Any) -> int:
    """How much of this person's recordings may be listened to in a day (owner decision 2027-01-02):
    the Free figure on the Free plan and when the plan cannot be told, else the paid one."""
    cfg, plans = container.settings.file_reader, getattr(container, "plans", None)
    if plans is None:
        return cfg.paid_daily_s
    try:
        workspace = await plans.metered_workspace(caller)
        if workspace is None:
            return cfg.paid_daily_s
        plan, _ = await plans.entitlement(workspace)
    except Exception:  # noqa: BLE001 - a plan that cannot be read is not "unlimited"
        return cfg.free_daily_s
    return cfg.free_daily_s if plan.id == "free" else cfg.paid_daily_s
