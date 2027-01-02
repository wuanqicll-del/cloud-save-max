from __future__ import annotations

import json
import time
import uuid
from dataclasses import dataclass
from threading import Lock
from typing import Any

from app.core.errors import ApiError
from app.extensions.adapters.drive_auth import DriveAuthRequired


@dataclass
class DriveAccountAuthSession:
    session_id: str
    account_id: int
    drive_type: str
    method: str
    adapter: Any
    payload: dict[str, Any]
    expires_at: float
    message: str = ""

    def status(self) -> dict[str, Any]:
        return {
            "account_id": self.account_id,
            "drive_type": self.drive_type,
            "method": self.method,
            "session_id": self.session_id,
            "payload": dict(self.payload),
        }

    def required_error(self) -> ApiError:
        return ApiError(
            code="DRIVE_ACCOUNT_AUTH_REQUIRED",
            message=self.message or "需要二次认证",
            http_status=409,
            detail=json.dumps(self.status(), ensure_ascii=False),
        )


_LOCK = Lock()
_SESSIONS: dict[str, DriveAccountAuthSession] = {}


def create_auth_session(
    *,
    account_id: int,
    drive_type: str,
    method: str,
    adapter: Any,
    payload: dict[str, Any],
    ttl_seconds: int = 600,
    message: str = "",
) -> DriveAccountAuthSession:
    now = time.time()
    session_id = uuid.uuid4().hex
    session = DriveAccountAuthSession(
        session_id=session_id,
        account_id=account_id,
        drive_type=drive_type,
        method=method,
        adapter=adapter,
        payload=dict(payload or {}),
        expires_at=now + ttl_seconds,
        message=message,
    )
    with _LOCK:
        _SESSIONS[session_id] = session
    return session


def create_auth_challenge(
    account_id: int, drive_type: str, adapter: Any, challenge: DriveAuthRequired,
) -> DriveAccountAuthSession:
    return create_auth_session(
        account_id=account_id,
        drive_type=drive_type,
        method=challenge.method,
        adapter=challenge.adapter or adapter,
        payload=challenge.payload,
        message=challenge.message,
    )


def get_auth_session(session_id: str) -> DriveAccountAuthSession | None:
    now = time.time()
    with _LOCK:
        session = _SESSIONS.get(session_id)
        if session is None:
            return None
        if session.expires_at <= now:
            _SESSIONS.pop(session_id, None)
            return None
        return session


def delete_auth_session(session_id: str) -> None:
    with _LOCK:
        _SESSIONS.pop(session_id, None)
