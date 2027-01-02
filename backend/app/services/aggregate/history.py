"""Pair an aggregate attempt with its parent history in the checkpoint transaction."""

from datetime import datetime

from sqlalchemy import func, update

from app.models.task_execution import TaskExecution


def start_sync_history(db, task_id, state, *, log=None, tree_summary=None):
    message = '转存完成，等待后台同步' if log is not None else '已提交聚合同步续接'
    if log is not None:
        log.line(message)
    row = TaskExecution(task_id=task_id, status='running', stage='aggregate', message=message,
                        started_at=log.started_at if log else datetime.now(), finished_at=None,
                        run_log=log.render() if log else message + '\n', tree_summary=tree_summary,
                        adapter_snapshot='{}', plugins_snapshot='[]')
    db.add(row)
    db.flush()
    state['drama_execution_id'] = row.id
    return row


def finish_sync_history(db, task_id, state, status, message):
    # Legacy checkpoints have no parent ID. Never infer it from the latest run.
    parent = state.get('drama_execution_id')
    if not parent:
        return
    target = update(TaskExecution).where(
        TaskExecution.id == parent, TaskExecution.task_id == task_id, TaskExecution.stage == 'aggregate',
        TaskExecution.status == 'running', TaskExecution.finished_at.is_(None),
    ).execution_options(synchronize_session=False)
    db.execute(target.values(status=status, finished_at=datetime.now(), message=message,
                             run_log=func.coalesce(TaskExecution.run_log, '') + message + '\n'))
