from __future__ import annotations

import logging
import os
from threading import Lock
from typing import Any

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.core.settings import settings
from app.db.session import SessionLocal
from app.extensions.runtime.task_executor.scheduled import run_drama_tasks
from app.services.audit_log_scheduler import get_or_create_audit_log_scheduler_setting, run_audit_log_cleanup
from app.services.drama.schedule import get_or_create_task_scheduler_setting
from app.services.drives.probe_schedule import get_or_create_drive_account_probe_scheduler_setting, run_drive_account_probe
from app.services.execution_history import run_sync_execution_recovery
from app.services.tmdb.schedule import get_or_create_tmdb_cache_scheduler_setting, run_tmdb_cache_refresh


logger = logging.getLogger(__name__)


def _run_if_current(run, model, setting_id, crontab, timezone) -> None:
    # A callback may already be in the pool when its schedule is replaced.
    with SessionLocal() as db:
        current = db.get(model, setting_id)
        if not current or not current.enabled or (current.crontab, current.timezone) != (crontab, timezone):
            return
    run()


class TaskSchedulerManager:
    def __init__(self):
        self.scheduler: BackgroundScheduler | None = None
        self._reload_lock = Lock()

    def start(self) -> None:
        if settings.environment == "test" or os.environ.get("PYTEST_CURRENT_TEST"):
            return
        if self.scheduler is not None:
            return
        self.scheduler = BackgroundScheduler(timezone="Asia/Shanghai")
        self.scheduler.start()
        self.reload()
        try:
            self.scheduler.add_job(
                run_sync_execution_recovery,
                trigger=CronTrigger(minute="*/10", timezone="Asia/Shanghai"),
                id="sync_execution_recovery",
                replace_existing=True,
                max_instances=1,
                coalesce=True,
                misfire_grace_time=60,
            )
        except Exception as e:
            logger.error(f"同步执行兜底调度加载失败: {e}")

    def shutdown(self) -> None:
        if self.scheduler is None:
            return
        self.scheduler.shutdown(wait=False)
        self.scheduler = None

    def commit_setting(self, db: Session, setting: object) -> None:
        db.commit()
        db.refresh(setting)
        self.reload()

    def reload(self) -> None:
        with self._reload_lock:
            self._reload_jobs()

    def _reload_jobs(self) -> None:
        if self.scheduler is None:
            return
        jobs = (
            ("drama_tasks", "任务调度", get_or_create_task_scheduler_setting, run_drama_tasks),
            ("tmdb_cache_refresh", "TMDB 缓存调度", get_or_create_tmdb_cache_scheduler_setting, run_tmdb_cache_refresh),
            ("drive_account_probe", "驱动账号探测调度", get_or_create_drive_account_probe_scheduler_setting, run_drive_account_probe),
            ("audit_log_cleanup", "审计日志清理调度", get_or_create_audit_log_scheduler_setting, run_audit_log_cleanup),
        )
        with SessionLocal() as db:
            for job_id, label, load, run in jobs:
                try:
                    setting = load(db)
                    db.commit()
                    db.refresh(setting)
                    self._apply_setting(setting, job_id, label, run)
                except OperationalError as e:
                    logger.error(f"{label}配置加载失败: {e}")
                    return
                except Exception as e:
                    logger.error(f"{label}配置应用失败: {e}")

    def _apply_setting(self, setting: Any, job_id: str, label: str, run) -> None:
        if self.scheduler is None:
            return
        enabled = setting.enabled if job_id == "drama_tasks" else getattr(setting, "enabled", False)
        if not enabled:
            if self.scheduler.get_job(job_id):
                self.scheduler.remove_job(job_id)
            return
        try:
            trigger = CronTrigger.from_crontab(str(setting.crontab), timezone=str(setting.timezone or "Asia/Shanghai"))
            self.scheduler.add_job(
                _run_if_current,
                args=(run, type(setting), setting.id, setting.crontab, setting.timezone),
                trigger=trigger,
                id=job_id,
                replace_existing=True,
                max_instances=1,
                coalesce=True,
                misfire_grace_time=60,
            )
        except Exception as e:
            logger.error(f"{label} crontab 无效 job_id={job_id} crontab={getattr(setting, 'crontab', '')}: {e}")
            if self.scheduler.get_job(job_id):
                self.scheduler.remove_job(job_id)


task_scheduler_manager = TaskSchedulerManager()
