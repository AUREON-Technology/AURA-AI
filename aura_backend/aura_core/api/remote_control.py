"""Phone <-> desktop IDE linking ("Connected desktops" / "Remote Control").

The contract is ``docs/superpowers/specs/2026-12-05-ide-remote-shared-contract.md``. Direction is
the reverse of ``/auth/desktop/pair``: the phone asks for a short key, the signed-in IDE accepts it.

    POST   /remote/pair/keys               phone: new key (6 chars, 10 minutes, single use)
    GET    /remote/pair/keys/{pairing_id}  phone: pending | linked | expired
    POST   /remote/pair/accept             desktop: spend a key
    GET    /remote/desktops                phone: linked desktops and whether one is online
    GET    /remote/phones                  desktop: linked phones
    DELETE /remote/desktops/{link_id}      either side unlinks (also ``/remote/phones/{link_id}``)

**A link grants nothing by itself.** Running anything on the computer still needs the daemon's own
remote-control switch and per-call confirmation on the phone (``aura_hostd`` ``task_handler``); a
link is a label of "this phone and this IDE belong to the same person", which is why both calls
need the same account (a key spent under another account answers like an unknown key).

State is held in this process (like ``services/device_pairing`` without Redis): a restart drops
pending keys, and the person asks for a new one. Links are rebuilt by pairing again. A deployment
running several workers must put this behind a shared store before relying on it.

No ``from __future__ import annotations``, like the other API modules.
"""

import secrets
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Callable

from ..domain.errors import NotFoundError, RateLimitedError

KEY_TTL = timedelta(minutes=10)
KEY_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"  # no 0/O/1/I/L: read off a phone, typed on a PC
KEY_LENGTH = 6
KEYS_PER_HOUR = 10
WRONG_KEYS = 5
WRONG_KEY_WINDOW = timedelta(minutes=10)
MAX_LINKS_PER_USER = 10

__all__ = ["RemotePairings", "normalize_key", "register_remote_control_ops"]


def normalize_key(raw: str) -> str:
    """``a7k 92x`` / ``A7K-92X`` -> ``A7K92X``. Anything not in the alphabet is dropped."""
    return "".join(c for c in raw.upper() if c in KEY_ALPHABET)


def _display(key: str) -> str:
    return f"{key[:3]}-{key[3:]}"


class RemotePairings:
    """Keys and links, per user. Pure: the clock is passed in, so expiry is tested without sleeping."""

    def __init__(self) -> None:
        self._pending: dict[str, dict[str, Any]] = {}  # pairing_id -> record
        self._by_key: dict[str, str] = {}  # normalized key -> pairing_id
        self._links: dict[str, dict[str, dict[str, Any]]] = {}  # user -> link_id -> link
        self._issued: dict[str, list[datetime]] = {}
        self._wrong: dict[str, list[datetime]] = {}

    # -- phone ----------------------------------------------------------------------------
    def create_key(self, user: str, now: datetime, *, phone_name: str | None = None) -> dict[str, Any]:
        recent = [t for t in self._issued.get(user, []) if now - t < timedelta(hours=1)]
        if len(recent) >= KEYS_PER_HOUR:
            raise RateLimitedError("Too many pairing keys; try again later.", retry_after=600)
        self._issued[user] = recent + [now]
        for pid, rec in list(self._pending.items()):
            if rec["user"] == user and rec["status"] == "pending":  # a new key cancels the old one
                self._drop(pid)
        pid = str(uuid.uuid4())
        key = "".join(secrets.choice(KEY_ALPHABET) for _ in range(KEY_LENGTH))
        while key in self._by_key:  # vanishingly rare; never hand out a live key twice
            key = "".join(secrets.choice(KEY_ALPHABET) for _ in range(KEY_LENGTH))
        expires = now + KEY_TTL
        self._pending[pid] = {"user": user, "key": key, "status": "pending", "expires_at": expires,
                              "phone_name": (phone_name or "")[:80] or None, "link": None}
        self._by_key[key] = pid
        return {"pairing_id": pid, "key": _display(key), "expires_in": int(KEY_TTL.total_seconds()),
                "expires_at": expires.isoformat().replace("+00:00", "Z")}

    def poll(self, user: str, pairing_id: str, now: datetime) -> dict[str, Any]:
        rec = self._pending.get(pairing_id)
        if rec is None or rec["user"] != user:
            raise NotFoundError("pairing not found", details={"pairing_id": pairing_id})
        if rec["status"] == "linked":
            link = rec["link"]
            return {"status": "linked", "desktop": {
                "link_id": link["link_id"], "device_name": link["device_name"], "platform": link["platform"]}}
        if now >= rec["expires_at"]:
            return {"status": "expired", "desktop": None}
        return {"status": "pending", "desktop": None}

    # -- desktop --------------------------------------------------------------------------
    def accept(self, user: str, raw_key: str, now: datetime, *, device_name: str, platform: str) -> dict[str, Any] | None:
        """The link, or ``None`` for every kind of bad key (unknown, expired, used, foreign account)."""
        wrong = [t for t in self._wrong.get(user, []) if now - t < WRONG_KEY_WINDOW]
        if len(wrong) >= WRONG_KEYS:
            raise RateLimitedError("Too many wrong keys; try again in a few minutes.", retry_after=600)
        pid = self._by_key.get(normalize_key(raw_key))
        rec = self._pending.get(pid) if pid else None
        ok = rec is not None and rec["user"] == user and rec["status"] == "pending" and now < rec["expires_at"]
        if not ok:
            self._wrong[user] = wrong + [now]
            return None
        mine = self._links.setdefault(user, {})
        if len(mine) >= MAX_LINKS_PER_USER:
            oldest = min(mine.values(), key=lambda l: l["linked_at"])
            mine.pop(oldest["link_id"], None)
        link = {"link_id": str(uuid.uuid4()), "device_name": (device_name or "Desktop")[:80],
                "platform": platform if platform in ("windows", "macos", "linux") else "unknown",
                "phone_name": rec["phone_name"], "linked_at": now, "last_seen_at": None}
        mine[link["link_id"]] = link
        rec["status"], rec["link"] = "linked", link
        self._by_key.pop(rec["key"], None)  # single use
        self._wrong.pop(user, None)
        return link

    # -- both -----------------------------------------------------------------------------
    def links(self, user: str) -> list[dict[str, Any]]:
        return sorted(self._links.get(user, {}).values(), key=lambda l: l["linked_at"], reverse=True)

    def touch(self, user: str, now: datetime) -> None:
        for link in self._links.get(user, {}).values():
            link["last_seen_at"] = now

    def unlink(self, user: str, link_id: str) -> bool:
        return self._links.get(user, {}).pop(link_id, None) is not None

    def _drop(self, pairing_id: str) -> None:
        rec = self._pending.pop(pairing_id, None)
        if rec is not None:
            self._by_key.pop(rec["key"], None)


def _iso(value: datetime | None) -> str | None:
    return value.isoformat().replace("+00:00", "Z") if value else None


def register_remote_control_ops(
    router: Any,
    container: Any,
    *,
    principal: Callable,
    idempotent: list,
    Depends: Any,
    JSONResponse: Any,
    enforce_rate_limit: Callable,
    Request: Any,
) -> None:
    from fastapi import HTTPException
    from pydantic import BaseModel, Field

    class AcceptRequest(BaseModel):
        key: str = Field(min_length=1, max_length=32)
        device_name: str = Field(default="Desktop", max_length=80)
        platform: str = Field(default="unknown", max_length=16)

    class CreateRequest(BaseModel):
        phone_name: str | None = Field(default=None, max_length=80)

    def pairings() -> RemotePairings:
        found = getattr(container, "remote_pairings", None)
        if found is None:
            found = RemotePairings()
            container.remote_pairings = found
        return found

    def person(caller: Any) -> str:
        if caller.is_service:
            raise NotFoundError("a service key has no linked devices")
        return caller.user_id.value

    def now() -> datetime:
        return container.clock.now() if getattr(container, "clock", None) else datetime.now(timezone.utc)

    async def daemon_state(caller: Any) -> tuple[bool, Any]:
        registry = getattr(container, "host_agent_registry", None)
        session = await registry.resolve(caller.user_id) if registry is not None else None
        if session is None:
            return False, None
        try:
            result = await session.call("list_roots", {}, timeout_s=5.0)
        except Exception:
            return True, None
        flag = result.get("remote_control") if isinstance(result, dict) else None
        return True, bool(flag) if isinstance(flag, bool) else None

    @router.post("/remote/pair/keys", status_code=201)
    async def create_key(request: Request, body: CreateRequest | None = None, caller: Any = Depends(principal)) -> Any:
        await enforce_rate_limit(request, caller, "read")
        return JSONResponse(status_code=201, content=pairings().create_key(
            person(caller), now(), phone_name=body.phone_name if body else None))

    @router.get("/remote/pair/keys/{pairing_id}")
    async def poll_key(request: Request, pairing_id: str, caller: Any = Depends(principal)) -> Any:
        await enforce_rate_limit(request, caller, "read")
        return JSONResponse(content=pairings().poll(person(caller), pairing_id, now()))

    @router.post("/remote/pair/accept")
    async def accept_key(request: Request, body: AcceptRequest, caller: Any = Depends(principal)) -> Any:
        await enforce_rate_limit(request, caller, "read")
        link = pairings().accept(person(caller), body.key, now(), device_name=body.device_name,
                                 platform=body.platform.lower())
        if link is None:
            raise HTTPException(status_code=400, detail="Key is invalid, expired, or already used.")
        return JSONResponse(content={"link_id": link["link_id"], "phone_name": link["phone_name"]})

    @router.get("/remote/desktops")
    async def list_desktops(request: Request, caller: Any = Depends(principal)) -> Any:
        await enforce_rate_limit(request, caller, "read")
        user = person(caller)
        online, remote = await daemon_state(caller)
        if online:
            pairings().touch(user, now())
        return JSONResponse(content={"desktops": [
            {"link_id": l["link_id"], "device_name": l["device_name"], "platform": l["platform"],
             "linked_at": _iso(l["linked_at"]), "online": online, "remote_control": remote}
            for l in pairings().links(user)]})

    @router.get("/remote/phones")
    async def list_phones(request: Request, caller: Any = Depends(principal)) -> Any:
        await enforce_rate_limit(request, caller, "read")
        return JSONResponse(content={"phones": [
            {"link_id": l["link_id"], "phone_name": l["phone_name"], "linked_at": _iso(l["linked_at"]),
             "last_seen_at": _iso(l["last_seen_at"])}
            for l in pairings().links(person(caller))]})

    async def _unlink(request: Request, link_id: str, caller: Any) -> Any:
        await enforce_rate_limit(request, caller, "read")
        return JSONResponse(content={"removed": pairings().unlink(person(caller), link_id)})

    @router.delete("/remote/desktops/{link_id}", dependencies=idempotent)
    async def unlink_desktop(request: Request, link_id: str, caller: Any = Depends(principal)) -> Any:
        return await _unlink(request, link_id, caller)

    @router.delete("/remote/phones/{link_id}", dependencies=idempotent)
    async def unlink_phone(request: Request, link_id: str, caller: Any = Depends(principal)) -> Any:
        return await _unlink(request, link_id, caller)
