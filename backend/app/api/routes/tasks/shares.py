from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from app.core.deps import require_permissions
from app.core.permissions import TASK_READ, TASK_WRITE
from app.db.session import get_db
from app.schemas.task_browse import (
    DriveBrowseIn,
    DriveBrowseOut,
    DriveMkdirIn,
    DriveMkdirOut,
    SharePreviewBatchIn,
    SharePreviewBatchOut,
    SharePreviewIn,
    SharePreviewOut,
    ShareValidateIn,
    ShareValidateOut,
)
from app.services.shares.batch import preview_share_batch
from app.services.shares.validation import validate_share_links, validate_share_links_streaming
from app.services.shares.preview import preview_share
from app.services.drives.browse import browse_drive, make_directory


router = APIRouter()


@router.post('/share/preview', response_model=SharePreviewOut, dependencies=[Depends(require_permissions(TASK_READ))])
def post_share_preview(payload: SharePreviewIn, db: Session = Depends(get_db)):
    return preview_share(payload, db)


@router.post("/share/preview-batch", response_model=SharePreviewBatchOut, dependencies=[Depends(require_permissions(TASK_READ))])
def post_share_preview_batch(payload: SharePreviewBatchIn, db: Session = Depends(get_db)):
    out, changed = preview_share_batch(db, payload)
    if changed:
        db.commit()
    return out


@router.post("/share/validate", response_model=ShareValidateOut, dependencies=[Depends(require_permissions(TASK_READ))])
def post_share_validate(payload: ShareValidateIn, db: Session = Depends(get_db)):
    """轻量级验证：只检查链接有效性 + 提取分享者信息"""
    return validate_share_links(db, payload.shareurls)


@router.post("/share/validate_stream", dependencies=[Depends(require_permissions(TASK_READ))])
def post_share_validate_stream(payload: ShareValidateIn, db: Session = Depends(get_db)):
    """流式验证：验证完一个链接立即返回结果"""

    def event_generator():
        for item in validate_share_links_streaming(db, payload.shareurls):
            yield f"data: {item.model_dump_json()}\n\n"
        yield "data: [DONE]\n\n"

    return StreamingResponse(event_generator(), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@router.post('/drive/browse', response_model=DriveBrowseOut, dependencies=[Depends(require_permissions(TASK_READ))])
def post_drive_browse(payload: DriveBrowseIn, db: Session = Depends(get_db)):
    return browse_drive(payload, db)


@router.post('/drive/mkdir', response_model=DriveMkdirOut, dependencies=[Depends(require_permissions(TASK_WRITE))])
def post_drive_mkdir(payload: DriveMkdirIn, db: Session = Depends(get_db)):
    return make_directory(payload, db)
