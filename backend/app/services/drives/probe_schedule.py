from __future__ import annotations

import logging
import time

from sqlalchemy import select
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.core.errors import ApiError
from app.db.session import SessionLocal, is_sqlite_locked_error
from app.models.drive_account import DriveAccount
from app.models.drive_account_probe_scheduler_setting import DriveAccountProbeSchedulerSetting
from app.services.drives.accounts import probe_drive_account, sign_in_drive_account
from app.services.notifications.sender import send_runtime
from app.services.notifications.task_notify import DRAMA_NOTIFY_TITLE
from app.services.scheduler_validation import apply_schedule

logger = logging.getLogger(__name__)


DEFAULT_DRIVE_ACCOUNT_PROBE_SCHEDULER_SETTING_ID = 1


def get_or_create_drive_account_probe_scheduler_setting(db: Session) -> DriveAccountProbeSchedulerSetting:
    item = db.get(DriveAccountProbeSchedulerSetting, DEFAULT_DRIVE_ACCOUNT_PROBE_SCHEDULER_SETTING_ID)
    if item is not None:
        return item
    item = DriveAccountProbeSchedulerSetting(id=DEFAULT_DRIVE_ACCOUNT_PROBE_SCHEDULER_SETTING_ID)
    db.add(item)
    db.flush()
    return item


def update_drive_account_probe_scheduler_setting(
    db: Session,
    *,
    enabled: bool | None = None,
    crontab: str | None = None,
    timezone: str | None = None,
    enabled_only: bool | None = None,
) -> DriveAccountProbeSchedulerSetting:
    item = get_or_create_drive_account_probe_scheduler_setting(db)
    apply_schedule(item, enabled=enabled, crontab=crontab, timezone=timezone)
    if enabled_only is not None:
        item.enabled_only = enabled_only
    db.flush()
    return item


def _status_notice(account, account_id: int, prev_status, prev_enabled: bool, *, error: str) -> str:
    lines = [
        "驱动账号状态异常",
        "触发: 自动探测",
        f"账号: {getattr(account, 'name', '')} (id={account_id})",
        f"类型: {getattr(account, 'drive_type', '')}",
        f"状态: {prev_status or '-'} -> {account.runtime_status or '-'}",
        f"启用: {prev_enabled} -> {bool(getattr(account, 'enabled', True))}",
    ]
    if error:
        lines.append(f"错误: {error}")
    return "\n".join(lines)


def _record_probe_failure(db: Session, account_id: int, error: str) -> None:
    try:
        account = db.get(DriveAccount, account_id)
        if account is None:
            return
        prev_status = account.runtime_status
        prev_enabled = bool(account.enabled)
        account.runtime_status = "inactive"
        account.last_error = error
        db.commit()
        if prev_enabled or prev_status == "active":
            notice = _status_notice(account, account_id, prev_status, prev_enabled, error=error)
            send_runtime(db, DRAMA_NOTIFY_TITLE, notice)
    except Exception:
        db.rollback()


def _probe(account_id: int) -> str | None:
    probed_status: str | None = None
    max_attempts = 3
    for attempt in range(1, max_attempts + 1):
        with SessionLocal() as db:
            try:
                account = db.get(DriveAccount, account_id)
                prev_status = getattr(account, "runtime_status", None) if account is not None else None
                prev_enabled = bool(getattr(account, "enabled", True)) if account is not None else True
                probed = probe_drive_account(db, account_id)
                new_status = getattr(probed, "runtime_status", None)
                new_enabled = bool(getattr(probed, "enabled", True))
                last_error = str(getattr(probed, "last_error", "") or "").strip()
                notify_content = None
                if (prev_enabled and not new_enabled) or (
                    prev_status == "active" and new_status in {"inactive", "error"} and new_status != prev_status
                ):
                    notify_content = _status_notice(probed, account_id, prev_status, prev_enabled, error=last_error)
                db.commit()
                if notify_content:
                    send_runtime(db, DRAMA_NOTIFY_TITLE, notify_content)
                probed_status = str(new_status or "").strip() or None
                break
            except OperationalError as exc:
                db.rollback()
                if attempt < max_attempts and is_sqlite_locked_error(exc):
                    time.sleep(0.2 * attempt)
                    continue
                logger.warning("驱动账号自动探测异常 account_id=%s err=%s", account_id, str(exc))
                break
            except Exception as exc:
                db.rollback()
                _record_probe_failure(db, account_id, str(exc))
                logger.warning("驱动账号自动探测失败 account_id=%s err=%s", account_id, str(exc))
                break
    return probed_status


def _sign_in(account_id: int) -> None:
    max_signin_attempts = 3
    for attempt in range(1, max_signin_attempts + 1):
        with SessionLocal() as sdb:
            try:
                sign_in_drive_account(sdb, account_id)
                sdb.commit()
                break
            except ApiError as exc:
                sdb.rollback()
                if exc.code in {"DRIVE_SIGNIN_UNSUPPORTED"}:
                    pass
                else:
                    logger.warning(
                        "驱动账号自动签到失败 account_id=%s code=%s msg=%s",
                        account_id,
                        exc.code,
                        exc.message,
                    )
                break
            except OperationalError as exc:
                sdb.rollback()
                if attempt < max_signin_attempts and is_sqlite_locked_error(exc):
                    time.sleep(0.2 * attempt)
                    continue
                logger.warning("驱动账号自动签到异常 account_id=%s err=%s", account_id, str(exc))
                break
            except Exception as exc:
                sdb.rollback()
                logger.warning("驱动账号自动签到异常 account_id=%s err=%s", account_id, str(exc))
                break


def run_drive_account_probe() -> None:
    with SessionLocal() as db:
        setting = get_or_create_drive_account_probe_scheduler_setting(db)
        db.commit()
        db.refresh(setting)
        enabled_only = bool(getattr(setting, "enabled_only", True))
        query = select(DriveAccount.id).where(DriveAccount.id > 0)
        if enabled_only:
            query = query.where(DriveAccount.enabled.is_(True))
        account_ids = db.scalars(query.order_by(DriveAccount.is_default.desc(), DriveAccount.id.asc())).all()

    for account_id in account_ids:
        if _probe(account_id) == "active":
            _sign_in(account_id)
