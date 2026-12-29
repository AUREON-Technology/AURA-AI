"""Firebase Cloud Messaging :class:`~aura_core.ports.push.PushSender` (ADR-060).

``firebase_admin`` is imported lazily, inside the call, like every vendor SDK here, and the app is
initialised on first send, from a service-account file (``AURA_PUSH_FCM_CREDENTIALS_FILE``) or from
the service account the deployment holds in its environment (``PushSettings.credentials_info``). The
key is asked for at that moment and not kept here. The blocking SDK call runs in a thread.
"""

from __future__ import annotations

import asyncio
import threading
import time
from collections.abc import Callable, Mapping
from typing import Any

from ..domain.push import PushDevice, PushMessage, PushOutcome

__all__ = ["ANDROID_CHANNEL_ID", "FcmPushSender"]

#: The channel the Android app makes for alerts (``AlertChannel.kt``). An app too old to have it falls
#: back to its default channel, so naming it never loses an alert.
ANDROID_CHANNEL_ID = "aura_alerts"

#: One HTTP attempt's limit. The SDK's own is 120 s, which would hold a thread for a dead network.
_HTTP_TIMEOUT_S = 8

# INVALID_ARGUMENT is not here on purpose: it also means a malformed message, and treating that as a dead
# token would delete working registrations on a payload bug. Compared without underscores: the SDK reports
# a wrong sender as ``SenderIdMismatchError`` under the general code PERMISSION_DENIED.
_DEAD = ("UNREGISTERED", "SENDERIDMISMATCH")
#: The service was busy or could not be reached: another attempt may work.
_RETRYABLE_CODES = ("UNAVAILABLE", "INTERNAL", "DEADLINE_EXCEEDED", "RESOURCE_EXHAUSTED", "ABORTED", "UNKNOWN")
_RETRYABLE_NAMES = ("TIMEOUT", "CONNECTIONERROR", "TRANSPORTERROR")


def _classify(exc: BaseException) -> PushOutcome:
    """The outcome of a failed send, by the error's type and code only: its message can hold a token."""
    code = str(getattr(exc, "code", "") or "").upper()
    name = type(exc).__name__
    if any(dead in code.replace("_", "") or dead in name.upper() for dead in _DEAD):
        return PushOutcome("invalid_token", name)
    retryable = code in _RETRYABLE_CODES or any(part in name.upper() for part in _RETRYABLE_NAMES)
    return PushOutcome("error", name, retryable=retryable)


class FcmPushSender:
    def __init__(
        self, credentials_file: str = "", *,
        credentials: Callable[[], Mapping[str, Any] | None] | None = None, app_name: str = "aura-push",
    ) -> None:
        self._file = credentials_file
        self._credentials = credentials
        self._name = app_name
        self._app: Any = None
        self._lock = threading.Lock()

    def _service_account(self) -> Any:
        if self._file:
            return self._file
        info = self._credentials() if self._credentials is not None else None
        if not info:
            raise RuntimeError("no Firebase service account")
        return dict(info)

    def _get_app(self) -> Any:
        with self._lock:
            if self._app is None:
                import firebase_admin
                from firebase_admin import credentials

                try:
                    self._app = firebase_admin.get_app(self._name)
                except ValueError:
                    self._app = firebase_admin.initialize_app(
                        credentials.Certificate(self._service_account()), name=self._name,
                        options={"httpTimeout": _HTTP_TIMEOUT_S})
            return self._app

    @staticmethod
    def build_message(device: PushDevice, message: PushMessage) -> Any:
        from firebase_admin import messaging

        apns = {}
        if message.collapse_key:
            apns["apns-collapse-id"] = message.collapse_key[:64]  # Apple's limit
        if message.ttl_s is not None:
            apns["apns-expiration"] = str(int(time.time()) + message.ttl_s)
        return messaging.Message(
            token=device.token,
            notification=messaging.Notification(title=message.title, body=message.body),
            data={str(k): str(v) for k, v in message.data.items()},
            android=messaging.AndroidConfig(
                priority="high", collapse_key=message.collapse_key or None, ttl=message.ttl_s,
                # The tag makes a repeat of the same alert replace the one already showing.
                notification=messaging.AndroidNotification(
                    channel_id=ANDROID_CHANNEL_ID, tag=message.collapse_key or None)),
            apns=messaging.APNSConfig(headers=apns),
        )

    def _send_blocking(self, device: PushDevice, message: PushMessage) -> PushOutcome:
        try:
            from firebase_admin import messaging

            app = self._get_app()
            messaging.send(self.build_message(device, message), app=app)
            return PushOutcome("delivered")
        except Exception as exc:  # the SDK raises its own types; classify by name/code, never leak a token
            return _classify(exc)

    async def send(self, device: PushDevice, message: PushMessage) -> PushOutcome:
        return await asyncio.to_thread(self._send_blocking, device, message)
