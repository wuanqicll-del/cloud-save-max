from __future__ import annotations

from sqlalchemy.orm import Session

from app.models.sync_execution import SyncExecution
from app.models.sync_task import SyncTask
from app.services.notifications.sender import send_runtime
from app.services.notifications.task_notify import DRAMA_NOTIFY_TITLE


def send_sync_execution_notification(db: Session, task: SyncTask, execution: SyncExecution) -> None:
    try:
        if execution.status != 'failed' or not execution.id:
            return
        parts = [
            f'❌同步《{task.name}》失败',
            f'模式: {task.mode}',
            f'源: {task.source_type}:{task.source_path}',
            f'目标: {task.target_type}:{task.target_path}',
        ]
        if execution.stage:
            parts.append(f'阶段: {execution.stage}')
        if execution.message:
            parts.append(f'原因: {execution.message}')
        send_runtime(db, DRAMA_NOTIFY_TITLE, '\n'.join(parts))
    except Exception:
        return
