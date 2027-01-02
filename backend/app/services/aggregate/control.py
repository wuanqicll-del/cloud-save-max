"""Manual commands for an aggregate owner and its current checkpoint."""
import json

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.errors import bad_request, not_found
from app.models.sync_execution import SyncExecution
from app.models.sync_task import SyncTask
from app.models.task import Task
from app.services.aggregate import sync
from app.services.aggregate.plan import reset_version


def _idle_owner(db: Session, task_id: int) -> tuple[Task, dict]:
    task = db.get(Task, task_id)
    extra = json.loads(task.extra_json or '{}') if task else {}
    if not extra.get('aggregate'):
        raise not_found('AGGREGATE_NOT_FOUND', '聚合任务不存在')
    if (extra.get('_aggregate_pending') or {}).get('status') == 'running':
        raise bad_request('AGGREGATE_BUSY', '聚合任务正在执行')
    return task, extra


def set_enabled(db: Session, task_id: int, enabled: bool) -> None:
    task, extra = _idle_owner(db, task_id)
    if enabled:
        extra.pop('aggregate_sync_paused', None)
    else:
        extra['aggregate_sync_paused'] = True
    changed = db.execute(update(Task).where(Task.id == task_id, Task.extra_json == task.extra_json)
                         .values(extra_json=json.dumps(extra, ensure_ascii=False))).rowcount
    if not changed:
        raise bad_request('AGGREGATE_BUSY', '聚合状态已变化，请刷新')


def reset_progress(db: Session, task_id: int, version: str) -> None:
    task, _ = _idle_owner(db, task_id)
    sync.reset_pending(db, task, version)


def cancel_queue(db: Session, task_id: int, version: str) -> None:
    task = db.get(Task, task_id)
    if not task or not sync.leave_queue(db, task, version, cancel=True):
        raise bad_request('AGGREGATE_CHANGED', '本次排队已结束或批次已变化，请刷新后确认')


def retry(db: Session, task_id: int, version: str) -> None:
    task, extra = _idle_owner(db, task_id)
    pending = extra.get('_aggregate_pending') or {}
    if not version or reset_version(pending) != version:
        raise bad_request('AGGREGATE_CHANGED', '没有可重试的当前批次，请刷新或从追剧任务发起')
    if pending.get('stage') == 'transfer':
        raise bad_request('AGGREGATE_TRANSFER', '请先从追剧任务核对转存结果')
    if pending.get('sync_only') or (pending.get('stage') != 'library' and not pending.get('files')):
        raise bad_request('AGGREGATE_MANIFEST', '缺少转存清单，请重置进度后重新执行追剧')
    uids = extra.get('aggregate_sync_uids') or []
    ids = db.scalars(select(SyncTask.id).where(SyncTask.uid.in_(uids), SyncTask.enabled.is_(True))).all()
    if len(ids) != 3:
        raise bad_request('AGGREGATE_MISSING', '请先检查并启用三个同步阶段')
    if db.scalar(select(SyncExecution.id).where(SyncExecution.sync_task_id.in_(ids), SyncExecution.status == 'running')):
        raise bad_request('AGGREGATE_BUSY', '关联同步正在执行，请稍后重试')
    # Claim commits the checkpoint and parent history before the worker can take the queue.
    state = sync.claim(db, task, queued=True)
    if not state:
        raise bad_request('AGGREGATE_BUSY', '任务已停用或正在执行，请刷新')
    if not sync.submit(task_id, state['attempt_id']):
        raise bad_request('AGGREGATE_QUEUE_FAILED', '后台同步未能启动，进度已保留，请重试')
