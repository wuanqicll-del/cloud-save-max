from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from app.core.deps import CurrentUser, get_current_user, require_permissions
from app.core.permissions import SYNC_WRITE, TASK_READ, TASK_WRITE
from app.db.session import get_db
from app.extensions.runtime.task_scheduler import task_scheduler_manager
from app.schemas.task_magic_regex import MagicRegexOut, MagicRegexRuleOut
from app.schemas.task_scheduler import TaskSchedulerSettingOut, TaskSchedulerSettingUpdateIn
from app.schemas.task import TaskCreateIn, TaskExecutionOut, TaskOut, TaskStatusIn, TaskUpdateIn
from app.services import audit
from app.services.drama.history import HistoryMode, execution_history, list_history, list_tasks, load_savepath_snapshot_map
from app.services.drama.schedule import get_or_create_task_scheduler_setting, update_task_scheduler_setting
from app.services.drama.tasks import (
    create_task,
    delete_task,
    set_task_enabled,
    update_task,
)
from app.services.drama.tmdb_status import load_tmdb_maps
from app.api.routes.tasks.output import task_out, execution_out
from app.api.routes.tasks import suggestions, progress, runs, shares


router = APIRouter()


def _scheduler_out(item) -> TaskSchedulerSettingOut:
    return TaskSchedulerSettingOut(enabled=item.enabled, crontab=item.crontab, timezone=item.timezone)


@router.get('/magic-regex', response_model=MagicRegexOut, dependencies=[Depends(require_permissions(TASK_READ))])
def list_magic_regex(db: Session = Depends(get_db)) -> MagicRegexOut:
    from app.services.magic_regex import list_enabled_effective_rules_for_picker

    rules = [
        MagicRegexRuleOut(key=item["key"], label=item.get("label"), pattern=item.get("pattern") or "", replace=item.get("replace") or "")
        for item in list_enabled_effective_rules_for_picker(db)
    ]
    return MagicRegexOut(rules=rules)


router.include_router(suggestions.router)


@router.get('', response_model=list[TaskOut], dependencies=[Depends(require_permissions(TASK_READ))])
def get_tasks(db: Session = Depends(get_db), history: HistoryMode = 'full'):
    items = list_tasks(db)
    executions = list_history(db, items, history)
    tmdb_status_map, tmdb_payload_map, tmdb_image_map = load_tmdb_maps(db, items)
    snapshot_map = load_savepath_snapshot_map(db, items)
    return [
        task_out(
            db,
            item,
            executions=executions.get(item.id, []),
            tmdb_status_map=tmdb_status_map,
            tmdb_payload_map=tmdb_payload_map,
            tmdb_image_map=tmdb_image_map,
            snapshot_map=snapshot_map,
        )
        for item in items
    ]


@router.get('/{task_id:int}/executions', response_model=list[TaskExecutionOut], dependencies=[Depends(require_permissions(TASK_READ))])
def get_task_executions(task_id: int, latest_log: bool = False, db: Session = Depends(get_db), execution_id: int | None = None):
    rows = execution_history(db, task_id, latest_log=latest_log, execution_id=execution_id)
    return [execution_out(row) for row in rows]


router.include_router(progress.router)


@router.post('', response_model=TaskOut, dependencies=[Depends(require_permissions(TASK_WRITE))])
def post_task(request: Request, payload: TaskCreateIn, current: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    task = create_task(db, can_write_sync=SYNC_WRITE in current.permissions, **payload.model_dump())
    audit.write_audit_log(db, actor_user_id=current.user.id, action='task.create', target_type='task', target_id=str(task.id), ip=request.client.host if request.client else None, user_agent=request.headers.get('user-agent'), success=True)
    db.commit()
    db.refresh(task)
    return task_out(db, task)


@router.patch('/{task_id:int}', response_model=TaskOut, dependencies=[Depends(require_permissions(TASK_WRITE))])
def patch_task(request: Request, task_id: int, payload: TaskUpdateIn, current: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    task = update_task(db, task_id, can_write_sync=SYNC_WRITE in current.permissions, **payload.model_dump(exclude_unset=True))
    audit.write_audit_log(db, actor_user_id=current.user.id, action='task.update', target_type='task', target_id=str(task_id), ip=request.client.host if request.client else None, user_agent=request.headers.get('user-agent'), success=True)
    db.commit()
    db.refresh(task)
    return task_out(db, task)


@router.patch('/{task_id:int}/status', response_model=TaskOut, dependencies=[Depends(require_permissions(TASK_WRITE))])
def patch_task_status(request: Request, task_id: int, payload: TaskStatusIn, current: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    task = set_task_enabled(db, task_id, payload.enabled)
    audit.write_audit_log(db, actor_user_id=current.user.id, action='task.status', target_type='task', target_id=str(task_id), ip=request.client.host if request.client else None, user_agent=request.headers.get('user-agent'), success=True, detail=f'enabled={payload.enabled}')
    db.commit()
    db.refresh(task)
    return task_out(db, task)


@router.delete('/{task_id:int}', dependencies=[Depends(require_permissions(TASK_WRITE))])
def delete_task_by_id(request: Request, task_id: int, current: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    delete_task(db, task_id, can_write_sync=SYNC_WRITE in current.permissions)
    audit.write_audit_log(db, actor_user_id=current.user.id, action='task.delete', target_type='task', target_id=str(task_id), ip=request.client.host if request.client else None, user_agent=request.headers.get('user-agent'), success=True)
    db.commit()
    return {'ok': True}


router.include_router(runs.router)


@router.get('/scheduler', response_model=TaskSchedulerSettingOut, dependencies=[Depends(require_permissions(TASK_READ))])
def get_task_scheduler_setting(db: Session = Depends(get_db)):
    setting = get_or_create_task_scheduler_setting(db)
    db.commit()
    db.refresh(setting)
    return _scheduler_out(setting)


@router.patch('/scheduler', response_model=TaskSchedulerSettingOut, dependencies=[Depends(require_permissions(TASK_WRITE))])
def patch_task_scheduler_setting(request: Request, payload: TaskSchedulerSettingUpdateIn, current: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    setting = update_task_scheduler_setting(db, **payload.model_dump(exclude_unset=True))
    audit.write_audit_log(db, actor_user_id=current.user.id, action='task.scheduler.update', target_type='task_scheduler_setting', target_id=str(setting.id), ip=request.client.host if request.client else None, user_agent=request.headers.get('user-agent'), success=True)
    task_scheduler_manager.commit_setting(db, setting)
    return _scheduler_out(setting)


router.include_router(shares.router)
