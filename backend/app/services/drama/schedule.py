from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.task_scheduler_setting import TaskSchedulerSetting
from app.services.scheduler_validation import apply_schedule


DEFAULT_TASK_SCHEDULER_SETTING_ID = 1


def get_or_create_task_scheduler_setting(db: Session) -> TaskSchedulerSetting:
    setting = (
        db.execute(select(TaskSchedulerSetting).where(TaskSchedulerSetting.id == DEFAULT_TASK_SCHEDULER_SETTING_ID))
        .scalars()
        .first()
    )
    if setting is not None:
        return setting
    setting = TaskSchedulerSetting(id=DEFAULT_TASK_SCHEDULER_SETTING_ID)
    db.add(setting)
    db.flush()
    return setting


def update_task_scheduler_setting(db: Session, *, enabled: bool | None = None, crontab: str | None = None, timezone: str | None = None) -> TaskSchedulerSetting:
    setting = get_or_create_task_scheduler_setting(db)
    apply_schedule(setting, enabled=enabled, crontab=crontab, timezone=timezone)
    db.flush()
    return setting
