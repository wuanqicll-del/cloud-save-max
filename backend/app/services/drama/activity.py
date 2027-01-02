from __future__ import annotations

import json
from collections import Counter
from threading import Lock
from contextlib import contextmanager

from sqlalchemy import event, select
from sqlalchemy.orm import Session

from app.core.errors import bad_request
from app.models.task import Task


# Ordinary drama runs only persist their execution record after the transfer.
_activity_lock = Lock()
_active_runs = Counter()
_transferring: set[str] = set()
_deleting = set()


def mark_transferring(uid: str) -> None:
    with _activity_lock:
        if _active_runs[uid]:
            _transferring.add(uid)


def drama_stage(uid: str, pending: dict | None) -> str | None:
    with _activity_lock:
        if not _active_runs[uid]:
            return None
        if pending:
            if pending['stage'] != 'transfer':
                return None
            # Reconciliation can resume a saved batch without a new save_file event.
            if pending.get('intent') or pending.get('files') or pending.get('primary'):
                return 'transfer'
        return 'transfer' if uid in _transferring else 'search'


def reserve_drama_deletion(db: Session, uid: str) -> None:
    deletion = db.get_transaction()
    with _activity_lock:
        if _active_runs[uid] or uid in _deleting:
            raise bad_request('TASK_BUSY', '追剧任务正在执行或删除，请稍后重试')
        _deleting.add(uid)

    @event.listens_for(db, 'after_transaction_end')
    def release(session, transaction):
        if transaction is deletion:
            with _activity_lock:
                _deleting.discard(uid)


@contextmanager
def running_drama(db: Session, task: Task):
    uid = task.task_uid
    with _activity_lock:
        if uid in _deleting:
            raise bad_request('TASK_BUSY', '追剧任务正在删除')
        if _active_runs[uid] and not json.loads(task.extra_json or '{}').get('aggregate'):
            raise bad_request('TASK_BUSY', '追剧任务正在执行，请勿重复提交')
        _active_runs[uid] += 1
    try:
        if db.scalar(select(Task.task_uid).where(Task.id == task.id)) != uid:
            raise bad_request('TASK_CHANGED', '追剧任务已删除，请刷新后重试')
        yield
    finally:
        with _activity_lock:
            _active_runs[uid] -= 1
            if not _active_runs[uid]:
                del _active_runs[uid]
                _transferring.discard(uid)
