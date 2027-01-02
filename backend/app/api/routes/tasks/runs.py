from datetime import datetime

from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from app.core.deps import (
    CurrentUser,
    get_current_user,
    get_current_user_scoped,
    require_permissions,
    require_permissions_scoped,
)
from app.core.permissions import TASK_RUN
from app.db.session import SessionLocal, get_db
from app.schemas.task import TaskCreateIn, TaskExecutionOut
from app.services import audit
from app.services.drama.tasks import get_task
from app.services.drama.manual import manual_runs, run_preview
from app.api.execution_stream import execution_stream
from app.api.routes.tasks.output import execution_out


router = APIRouter()


@router.post('/{task_id:int}/run', response_model=TaskExecutionOut, dependencies=[Depends(require_permissions(TASK_RUN))])
def post_run_task(request: Request, task_id: int, current: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    task = get_task(db, task_id)
    execution = manual_runs(db, task)
    audit.write_audit_log(db, actor_user_id=current.user.id, action='task.run', target_type='task', target_id=str(task_id), ip=request.client.host if request.client else None, user_agent=request.headers.get('user-agent'), success=execution.status in ('success', 'running'), detail=execution.message)
    db.commit()
    return execution_out(execution)


@router.post('/{task_id:int}/run/stream', dependencies=[Depends(require_permissions_scoped(TASK_RUN))])
def post_run_task_stream(request: Request, task_id: int, current: CurrentUser = Depends(get_current_user_scoped)):
    with SessionLocal() as adb:
        task = get_task(adb, task_id)
        init_payload = {
            "task_id": int(task.id),
            "taskname": str(task.taskname),
            "started_at": datetime.now().isoformat(),
        }
        audit.write_audit_log(
            adb,
            actor_user_id=current.user.id,
            action='task.run.stream',
            target_type='task',
            target_id=str(init_payload["task_id"]),
            ip=request.client.host if request.client else None,
            user_agent=request.headers.get('user-agent'),
            success=True,
        )
        adb.commit()

    def run(db, log):
        return execution_out(manual_runs(db, get_task(db, task_id), log=log))

    return execution_stream(init_payload, run, _failed_execution)


@router.post('/run/stream', dependencies=[Depends(require_permissions_scoped(TASK_RUN))])
def post_run_task_stream_by_payload(request: Request, payload: TaskCreateIn, current: CurrentUser = Depends(get_current_user_scoped)):
    init_payload = {
        "task_id": 0,
        "taskname": str(payload.taskname),
        "started_at": datetime.now().isoformat(),
        "preview": True,
    }
    with SessionLocal() as adb:
        audit.write_audit_log(
            adb,
            actor_user_id=current.user.id,
            action='task.run.preview_stream',
            target_type='task',
            target_id='0',
            ip=request.client.host if request.client else None,
            user_agent=request.headers.get('user-agent'),
            success=True,
            detail=str(payload.taskname or ""),
        )
        adb.commit()

    def run(db, log):
        return execution_out(run_preview(db, payload, log=log))

    return execution_stream(init_payload, run, _failed_execution)


def _failed_execution(initial, log, message):
    log.section("异常")
    log.line(message)
    return {
        "task_id": initial["task_id"],
        "tree_summary": None,
        "adapter_snapshot": {},
        "plugins_snapshot": [],
    }
