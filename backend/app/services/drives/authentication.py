"""Drive authentication transitions; callers own auditing and database transactions."""

from __future__ import annotations

import json
from typing import Any, Literal

from sqlalchemy.orm import Session

from app.core.errors import ApiError, bad_request, not_found
from app.extensions.adapters.aliyun_adapter import AliyunAdapter
from app.extensions.adapters.drive_auth import AuthMethod, DriveAuthRequired
from app.models.drive_account import DriveAccount
from app.services.drives.accounts import (
    get_drive_account,
    probe_drive_account,
    resolve_drive_account_config,
    update_drive_account,
)
from app.services.drives.auth_sessions import (
    DriveAccountAuthSession,
    create_auth_challenge,
    create_auth_session,
    delete_auth_session,
    get_auth_session,
)


def require_session(session_id: str, *methods: AuthMethod) -> DriveAccountAuthSession:
    session = get_auth_session(session_id)
    if session is None:
        raise not_found("DRIVE_ACCOUNT_AUTH_SESSION_NOT_FOUND", "认证会话已失效")
    if methods and session.method not in methods:
        raise bad_request("DRIVE_ACCOUNT_AUTH_METHOD_MISMATCH", "认证方式不匹配")
    return session


def _qrcode_data(response: dict, error: str) -> dict:
    if not isinstance(response, dict) or not response.get("success"):
        detail = str(response.get("message") or "") if isinstance(response, dict) else ""
        raise bad_request("DRIVE_ACCOUNT_AUTH_FAILED", error, detail=detail)
    return response.get("data") or {}


def start_qrcode(account: DriveAccount) -> DriveAccountAuthSession:
    if account.drive_type != "aliyun":
        raise bad_request("DRIVE_ACCOUNT_AUTH_UNSUPPORTED", "当前账号不支持扫码认证")
    data = _qrcode_data(AliyunAdapter.generate_qrcode(), "生成二维码失败")
    return create_auth_session(
        account_id=account.id,
        drive_type=account.drive_type,
        method="qrcode",
        adapter={"t": data.get("t") or "", "ck": data.get("ck") or ""},
        payload={"qrcode_url": data.get("qrCodeUrl") or "", "status": "NEW"},
    )


def poll_qrcode(db: Session, session_id: str) -> DriveAccount | DriveAccountAuthSession:
    session = require_session(session_id, "qrcode")
    meta = session.adapter or {}
    response = AliyunAdapter.query_qrcode_status(str(meta.get("t") or ""), str(meta.get("ck") or ""))
    data = _qrcode_data(response, "查询二维码状态失败")
    status = str(data.get("status") or "")
    token = str(data.get("refresh_token") or "")
    if status != "CONFIRMED" or not token:
        session.payload.update({"status": status, "message": str(data.get("message") or "")})
        return session

    delete_auth_session(session_id)
    account = get_drive_account(db, session.account_id)
    config = resolve_drive_account_config(account)
    config["refresh_token"] = token
    update_drive_account(db, account.id, config=config)
    return probe_drive_account(db, account.id)


def send_sms(session_id: str) -> tuple[int, Any]:
    session = require_session(session_id, "sms")
    return session.account_id, session.adapter.send_sms()


def submit_code(
    db: Session,
    session_id: str,
    code: str,
    *,
    method: Literal["captcha", "sms"] | None = None,
) -> DriveAccount | DriveAccountAuthSession:
    methods = (method,) if method is not None else ("captcha", "sms")
    session = require_session(session_id, *methods)
    adapter = session.adapter
    if session.method == "captcha":
        try:
            adapter.submit_captcha(code)
        except DriveAuthRequired as exc:
            delete_auth_session(session_id)
            return create_auth_challenge(session.account_id, session.drive_type, adapter, exc)
    else:
        adapter.submit_sms(code)

    delete_auth_session(session_id)
    config = adapter.export_runtime_config()
    update_drive_account(db, session.account_id, config=config)
    try:
        return probe_drive_account(db, session.account_id)
    except ApiError as exc:
        # Guangya may request SMS again when its profile endpoint fails after a successful sign-in.
        if session.method != "sms" or session.drive_type != "guangya" or exc.code != "DRIVE_ACCOUNT_AUTH_REQUIRED":
            raise
        account = get_drive_account(db, session.account_id)
        nickname = str(getattr(adapter, "nickname", "") or config.get("phone_number") or account.name or "").strip()
        username = str(config.get("phone_number") or nickname).strip()
        account.runtime_status = "active"
        account.last_error = None
        account.probe_fail_count = 0
        account.profile_json = json.dumps(
            {
                "drive_type": session.drive_type,
                "drive_name": str(getattr(adapter, "DRIVE_NAME", session.drive_type) or session.drive_type),
                "nickname": nickname,
                "username": username,
                "used_space": None,
                "total_space": None,
                "raw": {"auth_completed": True, "probe_fallback": True},
            },
            ensure_ascii=False,
        )
        return account
