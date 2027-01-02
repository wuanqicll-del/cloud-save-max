from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from app.core.deps import CurrentUser, get_current_user, require_permissions
from app.core.permissions import SYNC_RUN, SYNC_WRITE
from app.db.session import get_db
from app.services import audit
from app.services.aggregate import control


router = APIRouter()


@router.patch('/aggregate/{task_id:int}', dependencies=[Depends(require_permissions(SYNC_WRITE))])
def set_aggregate_enabled(task_id: int, enabled: bool, db: Session = Depends(get_db)):
    control.set_enabled(db, task_id, enabled)
    db.commit()
    return {'ok': True}


@router.post('/aggregate/{task_id:int}/reset', dependencies=[Depends(require_permissions(SYNC_WRITE))])
def reset_aggregate_progress(task_id: int, version: str, request: Request,
                             current: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    control.reset_progress(db, task_id, version)
    audit.write_audit_log(db, actor_user_id=current.user.id, action='aggregate.reset', target_type='task',
                          target_id=str(task_id), ip=request.client.host if request.client else None,
                          user_agent=request.headers.get('user-agent'))
    db.commit()
    return {'ok': True}


@router.post('/aggregate/{task_id:int}/cancel-queue', dependencies=[Depends(require_permissions(SYNC_RUN))])
def cancel_aggregate_queue(task_id: int, version: str, request: Request,
                           current: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    control.cancel_queue(db, task_id, version)
    audit.write_audit_log(db, actor_user_id=current.user.id, action='aggregate.cancel_queue', target_type='task',
                          target_id=str(task_id), ip=request.client.host if request.client else None,
                          user_agent=request.headers.get('user-agent'))
    db.commit()
    return {'ok': True}


@router.post('/aggregate/{task_id:int}/run', dependencies=[Depends(require_permissions(SYNC_RUN))])
def run_aggregate_sync(task_id: int, version: str, db: Session = Depends(get_db)):
    control.retry(db, task_id, version)
    return {'ok': True}
