from __future__ import annotations

import os
from datetime import datetime, timedelta

from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session

from app.models.sync_execution import SyncExecution
from app.models.sync_task_lock import SyncTaskLock

# A long scan may not emit heartbeats. Pool threads can outlive the individual run.
active_sync_runs: set[int] = set()


def abort_running_sync_executions_on_startup(db: Session) -> int:
    rows = (
        db.execute(select(SyncExecution).where(SyncExecution.status == "running", SyncExecution.finished_at.is_(None)))
        .scalars()
        .all()
    )
    if not rows:
        return 0
    now = datetime.now()
    for r in rows:
        r.status = "aborted"
        r.stage = "aborted"
        r.finished_at = now
        r.heartbeat_at = now
        r.message = "aborted: server restarted"
    return len(rows)


def abort_stale_running_sync_executions(db: Session, *, threshold_seconds: int) -> int:
    now = datetime.now()
    threshold = now - timedelta(seconds=int(threshold_seconds))
    stale = (SyncExecution.status == 'running', SyncExecution.finished_at.is_(None),
             func.coalesce(SyncExecution.heartbeat_at, SyncExecution.started_at) <= threshold)
    rows = db.execute(select(SyncExecution.id, SyncExecution.sync_task_id, SyncExecution.started_at,
                             SyncTaskLock.owner, SyncTaskLock.locked_at)
                      .outerjoin(SyncTaskLock, SyncTaskLock.sync_task_id == SyncExecution.sync_task_id)
                      .where(*stale)).all()
    n = 0
    for execution_id, task_id, started_at, owner, locked_at in rows:
        pid, sep, _ = (owner or '').partition(':')
        if execution_id in active_sync_runs or (sep and pid.isdecimal() and int(pid) != os.getpid()):
            continue
        changed = db.execute(update(SyncExecution).where(
            SyncExecution.id == execution_id, SyncExecution.sync_task_id == task_id,
            SyncExecution.started_at == started_at, *stale,
        ).values(status='aborted', stage='aborted', finished_at=now, heartbeat_at=now,
                 message='aborted: stale (no heartbeat > 2h)'))
        if not changed.rowcount:
            continue
        if locked_at is not None and locked_at <= started_at:
            running = select(SyncExecution.id).where(SyncExecution.sync_task_id == task_id,
                                                     SyncExecution.status == 'running').exists()
            db.execute(delete(SyncTaskLock).where(
                SyncTaskLock.sync_task_id == task_id, SyncTaskLock.owner == owner,
                SyncTaskLock.locked_at == locked_at, ~running,
            ))
        n += 1
    return n


def release_all_sync_task_locks_on_startup(db: Session) -> int:
    ids = db.execute(select(SyncTaskLock.sync_task_id)).scalars().all()
    if not ids:
        return 0
    db.execute(delete(SyncTaskLock))
    return len(ids)
