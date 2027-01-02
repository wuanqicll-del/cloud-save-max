from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from app.core.deps import CurrentUser, get_current_user, require_permissions
from app.core.permissions import TASK_WRITE
from app.db.session import get_db
from app.schemas.task import SavepathSnapshotSyncOut, StopCompletedDramaTasksOut
from app.services import audit
from app.services.drama.snapshot_sync import SnapshotStatus, sync_drama_snapshots, sync_task_snapshot
from app.services.drama.tmdb_status import stop_completed_tasks


router = APIRouter()


@router.post("/drama/stop-completed", response_model=StopCompletedDramaTasksOut, dependencies=[Depends(require_permissions(TASK_WRITE))])
def post_stop_completed_drama_tasks(request: Request, current: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    checked, matched_ids = stop_completed_tasks(db)
    stopped = len(matched_ids)

    audit.write_audit_log(
        db,
        actor_user_id=current.user.id,
        action="task.drama.stop_completed",
        target_type="task",
        target_id="drama",
        ip=request.client.host if request.client else None,
        user_agent=request.headers.get("user-agent"),
        success=True,
        detail=f"checked={checked}, matched={len(matched_ids)}, stopped={stopped}",
    )
    db.commit()

    return StopCompletedDramaTasksOut(checked=int(checked or 0), matched=len(matched_ids), stopped=stopped, task_ids=matched_ids[:50])


@router.post("/drama/savepath-snapshots/sync", response_model=SavepathSnapshotSyncOut, dependencies=[Depends(require_permissions(TASK_WRITE))])
def post_sync_drama_savepath_snapshots(
    request: Request, current: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)
):
    report = sync_drama_snapshots(db)
    if not report.checked:
        return report

    audit.write_audit_log(
        db,
        actor_user_id=current.user.id,
        action="task.drama.sync_savepath_snapshots",
        target_type="task",
        target_id="drama",
        ip=request.client.host if request.client else None,
        user_agent=request.headers.get("user-agent"),
        success=True,
        detail=f"checked={report.checked}, synced={report.synced}, skipped={report.skipped}, failed={report.failed}",
    )
    db.commit()
    return report


@router.post("/{task_id:int}/savepath-snapshot/sync", dependencies=[Depends(require_permissions(TASK_WRITE))])
def post_sync_single_savepath_snapshot(
    task_id: int,
    request: Request,
    current: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    status = sync_task_snapshot(db, task_id)
    if status is SnapshotStatus.NOT_FOUND:
        raise HTTPException(status_code=404, detail=status.value)
    if status is SnapshotStatus.NO_ACCOUNT:
        raise HTTPException(status_code=400, detail=status.value)
    db.commit()
    if status is SnapshotStatus.SKIPPED:
        raise HTTPException(status_code=500, detail=status.value)
    return {"ok": True}
