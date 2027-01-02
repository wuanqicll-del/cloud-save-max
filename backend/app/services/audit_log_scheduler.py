from __future__ import annotations

from datetime import datetime, timedelta, timezone

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.db.session import SessionLocal
from app.models.audit_log import AuditLog
from app.models.audit_log_scheduler_setting import AuditLogSchedulerSetting
from app.services.scheduler_validation import apply_schedule


def get_or_create_audit_log_scheduler_setting(db: Session) -> AuditLogSchedulerSetting:
    setting = db.query(AuditLogSchedulerSetting).first()
    if setting:
        return setting
    setting = AuditLogSchedulerSetting()
    db.add(setting)
    db.flush()
    return setting


def purge_old_audit_logs(db: Session, setting: AuditLogSchedulerSetting) -> int:
    cutoff = datetime.now(timezone.utc) - timedelta(days=max(1, setting.retention_days or 30))
    # A dequeued job may outlive its schedule. Check the policy in the DELETE itself.
    policy = AuditLogSchedulerSetting
    still_active = select(policy.id).where(
        policy.id == setting.id, policy.enabled.is_(True),
        policy.retention_days == setting.retention_days,
        policy.crontab == setting.crontab, policy.timezone == setting.timezone,
    ).exists()
    result = db.execute(delete(AuditLog).where(AuditLog.created_at < cutoff, still_active))
    return result.rowcount


def run_audit_log_cleanup() -> None:
    with SessionLocal() as db:
        setting = db.query(AuditLogSchedulerSetting).first()
        if setting is None or not setting.enabled:
            return
        purge_old_audit_logs(db, setting)
        db.commit()


def update_audit_log_scheduler_setting(db: Session, *, enabled: bool | None = None, crontab: str | None = None,
                                      timezone: str | None = None, retention_days: int | None = None) -> AuditLogSchedulerSetting:
    setting = get_or_create_audit_log_scheduler_setting(db)
    if enabled is False and crontab is None and timezone is None:
        # A malformed legacy schedule must not prevent switching it off.
        setting.enabled = False
    else:
        apply_schedule(setting, enabled=enabled, crontab=crontab, timezone=timezone)
    if retention_days is not None:
        setting.retention_days = retention_days
    return setting
