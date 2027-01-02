"""SSE transport for long-running tasks that outlive the HTTP request session."""
import json
import queue
import threading
from collections.abc import Callable
from datetime import datetime

from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.db.session import SessionLocal
from app.extensions.runtime.execution_log import ExecutionLog


def execution_stream(
    initial: dict,
    run: Callable[[Session, ExecutionLog], BaseModel],
    failure_fields: Callable[[dict, ExecutionLog, str], dict],
    *,
    progress: bool = False,
) -> StreamingResponse:
    events: queue.Queue[tuple[str, object] | None] = queue.Queue()

    def worker() -> None:
        log = ExecutionLog(
            emit_line=lambda line: events.put(("log", {"line": str(line)})),
            emit_stage=lambda stage: events.put(("stage", {"stage": str(stage)})),
            emit_progress=(lambda stats: events.put(("progress", dict(stats or {})))) if progress else None,
        )
        try:
            with SessionLocal() as db:
                try:
                    result = run(db, log).model_dump(mode="json")
                except Exception:
                    db.rollback()
                    raise
        except Exception as exc:
            message = getattr(exc, "message", None) or str(exc).strip() or type(exc).__name__
            result = {
                **failure_fields(initial, log, message),
                "id": 0,
                "status": "failed",
                "message": message,
                "started_at": log.started_at.isoformat(),
                "finished_at": datetime.now().isoformat(),
                "stage": log.stage,
                "run_log": log.render(),
            }
        events.put(("done", {"status": result["status"], "message": result["message"], "execution": result}))
        events.put(None)

    def event(name: str, data: object) -> bytes:
        return f"event: {name}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n".encode("utf-8")

    def stream():
        yield event("init", initial)
        while True:
            try:
                item = events.get(timeout=15)
            except queue.Empty:
                yield b": ping\n\n"
                continue
            if item is None:
                return
            yield event(*item)

    threading.Thread(target=worker, daemon=True).start()
    return StreamingResponse(
        stream(), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"}
    )
