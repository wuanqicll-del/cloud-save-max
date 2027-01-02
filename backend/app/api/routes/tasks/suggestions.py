import asyncio
import threading

from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from app.core.deps import require_permissions
from app.core.permissions import TASK_READ
from app.db.session import SessionLocal, get_db
from app.schemas.resource_search import TaskSuggestionListOut
from app.services.resource_search import fetch_task_suggestions
from app.services.shares.settings import sharer_names


router = APIRouter()


async def _suggestion_events(options: dict):
    loop = asyncio.get_running_loop()
    events = asyncio.Queue()
    cancelled = threading.Event()

    def run():
        sent = False

        def send(items, message, stats):
            nonlocal sent
            if cancelled.is_set():
                return
            batch = TaskSuggestionListOut(data=items, message=message, stats=stats)
            loop.call_soon_threadsafe(events.put_nowait, batch.model_dump_json())
            sent = True

        try:
            with SessionLocal() as db:
                items, changed, message = fetch_task_suggestions(db, **options, on_batch=send, cancelled=cancelled)
                if changed:
                    db.commit()
                if not sent:
                    send(items, message, {'total': 0})
        except Exception:
            error = TaskSuggestionListOut(success=False, message="搜索未完成，请重试")
            loop.call_soon_threadsafe(events.put_nowait, error.model_dump_json())
        finally:
            loop.call_soon_threadsafe(events.put_nowait, None)

    worker = loop.run_in_executor(None, run)
    try:
        while (event := await events.get()) is not None:
            yield f"data: {event}\n\n"
        await worker
        yield "data: [DONE]\n\n"
    finally:
        cancelled.set()


@router.get("/suggestions", response_model=TaskSuggestionListOut, dependencies=[Depends(require_permissions(TASK_READ))])
def get_task_suggestions(q: str = "", d: int = 0, drive_type: str = "", sf: str = "", se: str = "", df: str = "", sfm: str = "", sem: str = "", show_blocked: bool = False, db: Session = Depends(get_db), stream: bool = False) -> TaskSuggestionListOut | StreamingResponse:
    options = dict(keyword=q, deep=d, drive_type=drive_type.strip() or None, search_filter=sf, search_exclude=se,
                   search_date_from=df, search_filter_mode=sfm, search_exclude_mode=sem)
    if stream:
        return StreamingResponse(_suggestion_events(options), media_type="text/event-stream",
                                 headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})
    try:
        stats = {'total': 0}
        items, changed, msg = fetch_task_suggestions(db, **options, stats=stats)
        if changed:
            db.commit()
        # 标记屏蔽分享者（不过滤，只标记）
        if items:
            blocked_set = sharer_names(db, "blocked_sharers")
            for item in items:
                item["is_blocked_sharer"] = str(item.get("share_author_name") or "").strip() in blocked_set
        return TaskSuggestionListOut(success=True, data=items, message=msg, stats=stats)
    except Exception:
        return TaskSuggestionListOut(success=False, message='搜索未完成，请重试')
