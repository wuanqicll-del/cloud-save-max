from __future__ import annotations

import json
import logging
from datetime import datetime, timedelta
from itertools import batched

from sqlalchemy import and_, delete, select
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session, aliased

from app.db.session import SessionLocal
from app.models.sync_execution import SyncExecution
from app.models.sync_execution_file import SyncExecutionFile
from app.models.sync_task import SyncTask
from app.models.sync_task_lock import SyncTaskLock
from app.models.task import Task
from app.models.task_execution import TaskExecution
from app.models.task_savepath_snapshot import TaskSavepathSnapshot
from app.services.sync.recovery import abort_stale_running_sync_executions

logger = logging.getLogger(__name__)
RETENTION_DAYS = 30
MIN_HISTORY = 5
FINISHED = ('success', 'failed', 'skipped', 'aborted')


def _expired(model, owner, cutoff: datetime):
    # Only old candidates need a bounded lookup of the owner's latest finished runs.
    recent = aliased(model)
    keep = select(recent.id).where(
        getattr(recent, owner.key) == owner, recent.status.in_(FINISHED), recent.finished_at.is_not(None),
    ).correlate(model).order_by(recent.started_at.desc(), recent.id.desc()).limit(MIN_HISTORY)
    return and_(
        model.started_at < cutoff, model.finished_at < cutoff,
        model.status.in_(FINISHED), model.id.not_in(keep),
    )


def _pending_sync_ids(db: Session) -> set[int]:
    protected = set()
    for raw in db.scalars(select(Task.extra_json).where(Task.extra_json.contains('"_aggregate_pending"'))):
        pending = json.loads(raw).get('_aggregate_pending') or {}
        key = pending.get('execution_id')
        if key is not None:
            if not str(key).isdecimal() or int(key) <= 0:
                raise ValueError('Invalid aggregate execution ID')
            protected.add(int(key))
    return protected


def purge_old_executions(db: Session) -> int:
    db.flush()
    cutoff = datetime.now() - timedelta(days=RETENTION_DAYS)
    snapshot = select(TaskSavepathSnapshot.id).where(TaskSavepathSnapshot.task_execution_id == TaskExecution.id).exists()
    # The first write holds SQLite's writer lock while we check the aggregate checkpoints below.
    removed = db.execute(delete(TaskExecution).where(
        TaskExecution.task_id.in_(select(Task.id).where(Task.task_type == 'drama')),
        _expired(TaskExecution, TaskExecution.task_id, cutoff), ~snapshot,
    ).execution_options(synchronize_session=False)).rowcount

    try:
        protected = _pending_sync_ids(db)
    except (ValueError, TypeError, AttributeError, RecursionError):
        logger.warning('无法确认聚合续接记录，跳过本次同步历史清理')
        return removed

    unlocked = select(SyncTask.id).where(SyncTask.id.not_in(select(SyncTaskLock.sync_task_id)))
    expired = select(SyncExecution.id).where(
        SyncExecution.sync_task_id.in_(unlocked), _expired(SyncExecution, SyncExecution.sync_task_id, cutoff),
    )
    ids = [key for key in db.scalars(expired) if key not in protected]
    for batch in batched(ids, 500):
        db.execute(delete(SyncExecutionFile).where(SyncExecutionFile.sync_execution_id.in_(batch)))
        removed += db.execute(delete(SyncExecution).where(SyncExecution.id.in_(batch))).rowcount
    return removed


def run_sync_execution_recovery() -> None:
    with SessionLocal() as db:
        try:
            n = abort_stale_running_sync_executions(db, threshold_seconds=2 * 60 * 60)
            removed = purge_old_executions(db)
            if n or removed:
                db.commit()
            else:
                db.rollback()
        except OperationalError as e:
            logger.error(f"同步执行兜底调度失败: {e}")
            db.rollback()
        except Exception as e:
            logger.error(f"同步执行兜底调度异常: {e}")
            db.rollback()
