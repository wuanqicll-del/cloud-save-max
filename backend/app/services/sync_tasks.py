from __future__ import annotations

import json
import uuid
from pathlib import Path
import posixpath
from typing import Any
from datetime import datetime
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.core.errors import bad_request, not_found
from app.models.task import Task
from app.models.sync_execution import SyncExecution
from app.models.sync_execution_file import SyncExecutionFile
from app.models.sync_task import SyncTask
from app.models.sync_task_drama_link import SyncTaskDramaLink
from app.services.aggregate_plan import aggregate_roles, edit_stage
from app.services.sync_source_cleanup import discard_sync_cleanup


def _local_sync_root() -> Path:
    backend_dir = Path(__file__).resolve().parents[2]
    return backend_dir / "data" / "sync"


def _validate_local_relative(path: str) -> str:
    path = str(path or "").strip().replace("\\", "/").lstrip("/")
    if not path or path in {".", ".."}:
        raise bad_request("SYNC_LOCAL_PATH_INVALID", "本地路径无效")
    norm = posixpath.normpath(path)
    if norm.startswith("../") or norm == "..":
        raise bad_request("SYNC_LOCAL_PATH_FORBIDDEN", "本地路径不允许")
    return norm


def _validate_endpoint(tp: str, path: str) -> tuple[str, str]:
    tp = str(tp or "").strip().lower()
    if tp not in {"local", "openlist"}:
        raise bad_request("SYNC_ENDPOINT_INVALID", "无效的同步端点类型")
    if tp == "local":
        root = _local_sync_root()
        root.mkdir(parents=True, exist_ok=True)
        return tp, _validate_local_relative(path)
    p = str(path or "").strip()
    if not p:
        raise bad_request("SYNC_OPENLIST_PATH_INVALID", "OpenList 路径不能为空")
    return tp, p


def list_sync_tasks(db: Session) -> list[SyncTask]:
    return db.execute(select(SyncTask).options(selectinload(SyncTask.executions)).order_by(SyncTask.id.desc())).scalars().all()


def get_sync_task(db: Session, sync_task_id: int) -> SyncTask:
    task = (
        db.execute(select(SyncTask).options(selectinload(SyncTask.executions)).where(SyncTask.id == sync_task_id))
        .scalars()
        .first()
    )
    if task is None:
        raise not_found("SYNC_TASK_NOT_FOUND", "同步任务不存在")
    return task


def validate_source_cleanup(task: SyncTask, delete_extras: bool) -> None:
    if task.mode != 'one_way' or delete_extras:
        raise bad_request('SYNC_CLEANUP_CONFLICT', '删除源文件仅支持单向同步，不能同时删除目标端多余文件')
    if task.source_type != task.target_type:
        return
    paths = [posixpath.normpath('/' + p.replace('\\', '/').lstrip('/')) for p in (task.source_path, task.target_path)]
    if task.source_type == 'local':
        paths = [str((_local_sync_root() / p.lstrip('/')).resolve()) for p in paths]
    else:
        paths = [p.casefold() for p in paths]
    if posixpath.commonpath(paths) in paths:
        raise bad_request('SYNC_CLEANUP_OVERLAP', '删除源文件时，源目录和目标目录不能相同或互相包含')


def create_sync_task(
    db: Session,
    *,
    name: str,
    enabled: bool,
    source: dict[str, Any],
    target: dict[str, Any],
    mode: str,
    strategy: dict[str, Any],
    drama_task_uids: list[str] | None = None,
    addition: dict[str, Any] | None = None,
) -> SyncTask:
    st, sp = _validate_endpoint(source.get("type"), source.get("path"))
    tt, tp = _validate_endpoint(target.get("type"), target.get("path"))
    mode = str(mode or "one_way").strip() or "one_way"
    if mode not in {"one_way", "two_way"}:
        raise bad_request("SYNC_MODE_INVALID", "无效的同步模式")
    task = SyncTask(
        uid=uuid.uuid4().hex,
        name=str(name or "").strip(),
        enabled=bool(enabled),
        source_type=st,
        source_path=sp,
        target_type=tt,
        target_path=tp,
        mode=mode,
        strategy_json=json.dumps(strategy or {}, ensure_ascii=False),
        addition_json=json.dumps(addition or {}, ensure_ascii=False),
        created_at=datetime.now(),
        updated_at=datetime.now()
    )
    if (strategy or {}).get('delete_source_after_success') is True:
        validate_source_cleanup(task, strategy.get('one_way_delete_extras', False))
    db.add(task)
    db.flush()
    _replace_drama_links(db, sync_task_uid=str(task.uid), drama_task_uids=drama_task_uids)
    return task


def update_sync_task(db: Session, sync_task_id: int, *, internal=False, **payload: Any) -> SyncTask:
    task = get_sync_task(db, sync_task_id)
    if not internal:
        for role in aggregate_roles(db).get(task.uid, []):
            if role['managed']:
                return edit_stage(db, task, role, payload)
            owner = db.get(Task, role['task_id'])
            if json.loads(owner.extra_json).get('_aggregate_pending'):
                raise bad_request('AGGREGATE_PENDING', '请先完成待续接的聚合同步再编辑')
    endpoints = (task.source_type, task.source_path, task.target_type, task.target_path)
    if "name" in payload and payload["name"] is not None:
        task.name = str(payload["name"]).strip()
    if "enabled" in payload and payload["enabled"] is not None:
        task.enabled = bool(payload["enabled"])
    if "mode" in payload and payload["mode"] is not None:
        mode = str(payload["mode"] or "").strip() or "one_way"
        if mode not in {"one_way", "two_way"}:
            raise bad_request("SYNC_MODE_INVALID", "无效的同步模式")
        task.mode = mode
    if "source" in payload and payload["source"] is not None:
        st, sp = _validate_endpoint(payload["source"].get("type"), payload["source"].get("path"))
        task.source_type = st
        task.source_path = sp
    if "target" in payload and payload["target"] is not None:
        tt, tp = _validate_endpoint(payload["target"].get("type"), payload["target"].get("path"))
        task.target_type = tt
        task.target_path = tp
    if "strategy" in payload and payload["strategy"] is not None:
        task.strategy_json = json.dumps(payload["strategy"] or {}, ensure_ascii=False)
    strategy = json.loads(task.strategy_json or '{}')
    if strategy.get('delete_source_after_success') is True:
        validate_source_cleanup(task, strategy.get('one_way_delete_extras', False))
    if endpoints != (task.source_type, task.source_path, task.target_type, task.target_path) or (
        payload.get('strategy') is not None and strategy.get('delete_source_after_success') is not True
    ):
        discard_sync_cleanup(db, task.uid)
    if "addition" in payload and payload["addition"] is not None:
        task.addition_json = json.dumps(payload["addition"] or {}, ensure_ascii=False)
    if "drama_task_uids" in payload:
        _replace_drama_links(db, sync_task_uid=str(task.uid), drama_task_uids=payload.get("drama_task_uids"))
    task.updated_at = datetime.now()
    db.flush()
    return task


def _normalize_task_uids(value: list[str] | None) -> list[str]:
    if not value:
        return []
    seen: set[str] = set()
    out: list[str] = []
    for raw in value:
        uid = str(raw or "").strip()
        if not uid or uid in seen:
            continue
        seen.add(uid)
        out.append(uid)
    return out


def _validate_drama_task_uids(db: Session, task_uids: list[str]) -> None:
    if not task_uids:
        return
    rows = db.execute(select(Task.task_uid).where(Task.task_uid.in_(task_uids), Task.task_type == "drama")).scalars().all()
    existing = {str(x) for x in rows if x}
    missing = [uid for uid in task_uids if uid not in existing]
    if missing:
        raise bad_request("SYNC_DRAMA_TASK_NOT_FOUND", "关联追剧任务不存在或不是追剧任务", detail=",".join(missing[:20]))


def _replace_drama_links(db: Session, *, sync_task_uid: str, drama_task_uids: list[str] | None) -> None:
    uids = _normalize_task_uids(drama_task_uids)
    _validate_drama_task_uids(db, uids)
    db.query(SyncTaskDramaLink).filter(SyncTaskDramaLink.sync_task_uid == str(sync_task_uid)).delete(synchronize_session=False)
    if uids:
        db.add_all([SyncTaskDramaLink(sync_task_uid=str(sync_task_uid), task_uid=str(uid)) for uid in uids])
    db.flush()


def delete_sync_task(db: Session, sync_task_id: int) -> None:
    task = get_sync_task(db, sync_task_id)
    if task.uid in aggregate_roles(db):
        raise bad_request('AGGREGATE_LINKED', '该阶段仍被聚合追剧使用，请先解除关联')
    discard_sync_cleanup(db, task.uid)
    db.query(SyncTaskDramaLink).filter(SyncTaskDramaLink.sync_task_uid == str(task.uid)).delete(synchronize_session=False)
    db.delete(task)
    db.flush()


def list_sync_executions(db: Session, sync_task_id: int, *, limit: int = 20) -> list[SyncExecution]:
    get_sync_task(db, sync_task_id)
    q = select(SyncExecution).where(SyncExecution.sync_task_id == sync_task_id).order_by(SyncExecution.id.desc())
    if limit > 0:
        q = q.limit(limit)
    return db.execute(q).scalars().all()


def list_sync_execution_files(
    db: Session,
    sync_task_id: int,
    sync_execution_id: int,
    *,
    offset: int = 0,
    limit: int = 500,
) -> list[SyncExecutionFile]:
    get_sync_task(db, sync_task_id)
    exe = (
        db.execute(select(SyncExecution).where(SyncExecution.id == sync_execution_id, SyncExecution.sync_task_id == sync_task_id))
        .scalars()
        .first()
    )
    if exe is None:
        raise not_found("SYNC_EXECUTION_NOT_FOUND", "同步执行不存在")
    q = (
        select(SyncExecutionFile)
        .where(SyncExecutionFile.sync_execution_id == sync_execution_id)
        .order_by(SyncExecutionFile.path.asc())
        .offset(max(0, int(offset)))
    )
    if int(limit) > 0:
        q = q.limit(int(limit))
    return db.execute(q).scalars().all()


def local_sync_root() -> Path:
    root = _local_sync_root()
    root.mkdir(parents=True, exist_ok=True)
    return root


def browse_local_dir(dir_path: str) -> tuple[str, bool, list[dict[str, object]], list[dict[str, str]]]:
    root = local_sync_root()
    raw = str(dir_path or "").strip().replace("\\", "/").lstrip("/")
    if not raw:
        base = root
        rel = ""
    else:
        rel = _validate_local_relative(raw)
        base = root / rel

    segments = [s for s in rel.split("/") if s]
    paths: list[dict[str, str]] = []
    for i, name in enumerate(segments):
        p = "/".join(segments[: i + 1])
        paths.append({"name": name, "path": p})

    if not base.exists() or not base.is_dir():
        return rel, False, [], paths

    items: list[dict[str, object]] = []
    for it in sorted(base.iterdir(), key=lambda p: p.name.lower()):
        try:
            st = it.stat()
        except Exception:
            st = None
        is_dir = it.is_dir()
        items.append(
            {
                "name": it.name,
                "path": (f"{rel}/{it.name}".lstrip("/") if rel else it.name),
                "is_dir": is_dir,
                "updated_at": int(st.st_mtime) if st is not None else None,
                "size": int(st.st_size) if (st is not None and not is_dir) else None,
            }
        )
    return rel, True, items, paths
