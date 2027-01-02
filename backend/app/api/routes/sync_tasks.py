import json
from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from app.core.deps import (
    CurrentUser,
    get_current_user,
    get_current_user_scoped,
    require_permissions,
    require_permissions_scoped,
)
from app.core.permissions import SYNC_READ, SYNC_RUN, SYNC_WRITE
from app.db.session import SessionLocal, get_db
from app.extensions.runtime.sync_executor import SyncExecutor
from app.models.sync_execution import SyncExecution
from app.models.sync_task import SyncTask
from app.schemas.sync_execution_files import SyncExecutionFileOut
from app.schemas.sync_task import (
    SyncCancelIn,
    SyncExecutionOut,
    SyncRunIn,
    SyncTaskCreateIn,
    SyncTaskOut,
    SyncTaskUpdateIn,
)
from app.schemas.path_browse import PathBrowseIn, PathBrowseItemOut, PathBrowseOut, PathBrowsePathOut
from app.services import audit
from app.services.sync.control import request_sync_cancel, require_not_running
from app.services.sync.paths import browse_local_dir
from app.services.sync.queries import linked_drama_uids, list_sync_execution_files, list_sync_executions, list_sync_task_views
from app.services.sync.tasks import (
    create_sync_task,
    delete_sync_task,
    get_sync_task,
    update_sync_task,
)
from app.api.routes.aggregate_sync import router as aggregate_router
from app.api.execution_stream import execution_stream


router = APIRouter()


def _task_out(item: SyncTask, *, drama_task_uids: list[str] | None = None, roles=None, latest=None) -> SyncTaskOut:
    strategy = {}
    if item.strategy_json:
        try:
            strategy = json.loads(item.strategy_json)
        except Exception:
            strategy = {}
    addition = {}
    raw_addition = getattr(item, "addition_json", None)
    if raw_addition:
        try:
            parsed = json.loads(raw_addition)
        except Exception:
            parsed = None
        if isinstance(parsed, dict):
            addition = parsed
    return SyncTaskOut(
        id=item.id,
        uid=item.uid,
        name=item.name,
        enabled=item.enabled,
        source={"type": item.source_type, "path": item.source_path},
        target={"type": item.target_type, "path": item.target_path},
        mode=item.mode,
        strategy=strategy,
        drama_task_uids=list(drama_task_uids or []),
        aggregate_roles=roles or [],
        latest_execution=_execution_out(latest, include_log=False) if latest else None,
        addition=addition,
        created_at=item.created_at,
        updated_at=item.updated_at,
    )


def _execution_out(item: SyncExecution, *, include_log=True) -> SyncExecutionOut:
    stats: dict[str, Any] = {}
    if item.stats_json:
        try:
            parsed = json.loads(item.stats_json)
        except Exception:
            parsed = None
        if isinstance(parsed, dict):
            stats = parsed
    return SyncExecutionOut(
        id=item.id,
        sync_task_id=item.sync_task_id,
        status=item.status,
        started_at=item.started_at,
        finished_at=item.finished_at,
        stage=item.stage,
        run_log=item.run_log if include_log else None,
        stats=stats,
        message=item.message,
        cancel_requested_at=getattr(item, "cancel_requested_at", None),
        cancel_requested_by=getattr(item, "cancel_requested_by", None),
        cancel_message=getattr(item, "cancel_message", None),
    )


@router.post(
    "/{sync_task_id:int}/executions/{sync_execution_id:int}/cancel",
    response_model=SyncExecutionOut,
    dependencies=[Depends(require_permissions(SYNC_RUN))],
)
def post_cancel_sync_execution(
    request: Request,
    sync_task_id: int,
    sync_execution_id: int,
    payload: SyncCancelIn | None = None,
    current: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    execution, changed = request_sync_cancel(
        db,
        sync_task_id,
        execution_id=sync_execution_id,
        actor_user_id=int(current.user.id),
        cancel_message=str(payload.message) if payload and payload.message else None,
    )
    if changed:
        audit.write_audit_log(
            db,
            actor_user_id=current.user.id,
            action="sync_task.execution.cancel",
            target_type="sync_execution",
            target_id=str(sync_execution_id),
            ip=request.client.host if request.client else None,
            user_agent=request.headers.get("user-agent"),
            success=True,
            detail=execution.cancel_message,
        )
        db.commit()
        db.refresh(execution)

    return _execution_out(execution)


@router.get("", response_model=list[SyncTaskOut], dependencies=[Depends(require_permissions(SYNC_READ))])
def get_sync_tasks(current: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    return [
        _task_out(view.task, drama_task_uids=view.drama_task_uids, roles=view.aggregate_roles, latest=view.latest_execution)
        for view in list_sync_task_views(db)
    ]


router.include_router(aggregate_router)


@router.post("", response_model=SyncTaskOut, dependencies=[Depends(require_permissions(SYNC_WRITE))])
def post_sync_task(request: Request, payload: SyncTaskCreateIn, current: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    task = create_sync_task(
        db,
        name=payload.name,
        enabled=payload.enabled,
        source=payload.source.model_dump(mode="json"),
        target=payload.target.model_dump(mode="json"),
        mode=payload.mode,
        strategy=payload.strategy.model_dump(mode="json"),
        drama_task_uids=list(payload.drama_task_uids or []),
        addition=payload.addition,
    )
    audit.write_audit_log(
        db,
        actor_user_id=current.user.id,
        action="sync_task.create",
        target_type="sync_task",
        target_id=str(task.id),
        ip=request.client.host if request.client else None,
        user_agent=request.headers.get("user-agent"),
        success=True,
    )
    db.commit()
    db.refresh(task)
    return _task_out(task, drama_task_uids=linked_drama_uids(db, task.uid))


@router.patch("/{sync_task_id:int}", response_model=SyncTaskOut, dependencies=[Depends(require_permissions(SYNC_WRITE))])
def patch_sync_task(request: Request, sync_task_id: int, payload: SyncTaskUpdateIn, current: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    task = update_sync_task(db, sync_task_id, **payload.model_dump(exclude_unset=True))
    audit.write_audit_log(
        db,
        actor_user_id=current.user.id,
        action="sync_task.update",
        target_type="sync_task",
        target_id=str(sync_task_id),
        ip=request.client.host if request.client else None,
        user_agent=request.headers.get("user-agent"),
        success=True,
    )
    db.commit()
    db.refresh(task)
    return _task_out(task, drama_task_uids=linked_drama_uids(db, task.uid))


@router.delete("/{sync_task_id:int}", dependencies=[Depends(require_permissions(SYNC_WRITE))])
def delete_sync_task_by_id(request: Request, sync_task_id: int, current: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    delete_sync_task(db, sync_task_id)
    audit.write_audit_log(
        db,
        actor_user_id=current.user.id,
        action="sync_task.delete",
        target_type="sync_task",
        target_id=str(sync_task_id),
        ip=request.client.host if request.client else None,
        user_agent=request.headers.get("user-agent"),
        success=True,
    )
    db.commit()
    return {"ok": True}


@router.get("/{sync_task_id:int}/executions", response_model=list[SyncExecutionOut], dependencies=[Depends(require_permissions(SYNC_READ))])
def get_sync_task_executions(sync_task_id: int, current: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    return [_execution_out(e) for e in list_sync_executions(db, sync_task_id)]


@router.get("/{sync_task_id:int}/executions/latest", response_model=SyncExecutionOut | None, dependencies=[Depends(require_permissions(SYNC_READ))])
def get_sync_task_execution_latest(
    sync_task_id: int,
    max_log_chars: int = 0,
    current: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
    execution_id: int | None = None,
):
    rows = list_sync_executions(db, sync_task_id, execution_id=execution_id, limit=1)
    if not rows:
        return None
    out = _execution_out(rows[0])
    if max_log_chars and out.run_log and len(out.run_log) > max_log_chars:
        out.run_log = out.run_log[-int(max_log_chars) :]
    return out


@router.get(
    "/{sync_task_id:int}/executions/{sync_execution_id:int}/files",
    response_model=list[SyncExecutionFileOut],
    dependencies=[Depends(require_permissions(SYNC_READ))],
)
def get_sync_execution_files(
    sync_task_id: int,
    sync_execution_id: int,
    offset: int = 0,
    limit: int = 500,
    current: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    rows = list_sync_execution_files(db, sync_task_id, sync_execution_id, offset=offset, limit=limit)
    return [
        SyncExecutionFileOut(
            id=r.id,
            sync_execution_id=r.sync_execution_id,
            path=r.path,
            action=r.action,
            status=r.status,
            size=r.size,
            message=r.message,
            updated_at=r.updated_at,
            created_at=r.created_at,
        )
        for r in rows
    ]


@router.post("/local/browse", response_model=PathBrowseOut, dependencies=[Depends(require_permissions(SYNC_READ))])
def post_local_browse(payload: PathBrowseIn, current: CurrentUser = Depends(get_current_user)) -> PathBrowseOut:
    rel, exists, items, paths = browse_local_dir(payload.path)
    out_items = [
        PathBrowseItemOut(
            name=str(it["name"]),
            path=str(it["path"]),
            is_dir=bool(it.get("is_dir")),
            updated_at=it.get("updated_at"),
            size=it.get("size"),
        )
        for it in items[: int(payload.max_items)]
    ]
    out_paths = [PathBrowsePathOut(name=str(p["name"]), path=str(p["path"])) for p in paths]
    return PathBrowseOut(dir_path=str(rel), exists=bool(exists), paths=out_paths, items=out_items)


@router.post("/{sync_task_id:int}/run", response_model=SyncExecutionOut, dependencies=[Depends(require_permissions(SYNC_RUN))])
def post_run_sync_task(
    request: Request,
    sync_task_id: int,
    payload: SyncRunIn | None = None,
    current: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    override = payload.strategy.model_dump(mode="json") if payload and payload.strategy else None
    require_not_running(db, sync_task_id)
    task = get_sync_task(db, sync_task_id)
    execution = SyncExecutor(db).run_sync_task(task, strategy_override=override)
    audit.write_audit_log(
        db,
        actor_user_id=current.user.id,
        action="sync_task.run",
        target_type="sync_task",
        target_id=str(sync_task_id),
        ip=request.client.host if request.client else None,
        user_agent=request.headers.get("user-agent"),
        success=execution.status == "success",
        detail=execution.message,
    )
    db.commit()
    db.refresh(execution)
    return _execution_out(execution)


@router.post("/{sync_task_id:int}/run/stream", dependencies=[Depends(require_permissions_scoped(SYNC_RUN))])
def post_run_sync_task_stream(
    request: Request,
    sync_task_id: int,
    payload: SyncRunIn | None = None,
    current: CurrentUser = Depends(get_current_user_scoped),
):
    init_payload = {"sync_task_id": int(sync_task_id), "started_at": datetime.now().isoformat()}
    with SessionLocal() as adb:
        require_not_running(adb, sync_task_id)
        audit.write_audit_log(
            adb,
            actor_user_id=current.user.id,
            action="sync_task.run.stream",
            target_type="sync_task",
            target_id=str(sync_task_id),
            ip=request.client.host if request.client else None,
            user_agent=request.headers.get("user-agent"),
            success=True,
        )
        adb.commit()

    override = payload.strategy.model_dump(mode="json") if payload and payload.strategy else None

    def run(db, log):
        def started(execution: SyncExecution) -> None:
            # The initial stream event precedes the transaction that assigns this ID.
            log.progress({
                "sync_task_id": sync_task_id,
                "execution_id": execution.id,
                "started_at": execution.started_at.isoformat(),
            })

        task = get_sync_task(db, sync_task_id)
        execution = SyncExecutor(db).run_sync_task(task, log=log, strategy_override=override, on_started=started)
        db.commit()
        db.refresh(execution)
        return _execution_out(execution)

    def failed(initial, _log, _message):
        return {"sync_task_id": initial["sync_task_id"], "stats": {}}

    return execution_stream(init_payload, run, failed, progress=True)
