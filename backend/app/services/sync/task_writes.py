"""Shared writes for ordinary sync tasks and the stages of an aggregate plan."""
from __future__ import annotations

import json
import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.errors import bad_request
from app.models.sync_file_snapshot import SyncFileSnapshot
from app.models.sync_task import SyncTask
from app.models.sync_task_drama_link import SyncTaskDramaLink
from app.models.task import Task
from app.services.sync.paths import validate_endpoint, validate_sync_deletions
from app.services.sync.source_cleanup import discard_sync_cleanup


def _validate_mode(value: str) -> str:
    mode = str(value or "one_way").strip() or "one_way"
    if mode not in {"one_way", "two_way"}:
        raise bad_request("SYNC_MODE_INVALID", "无效的同步模式")
    return mode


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
    st, sp = validate_endpoint(source)
    tt, tp = validate_endpoint(target)
    mode = _validate_mode(mode)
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
    validate_sync_deletions(task, delete_source=(strategy or {}).get('delete_source_after_success') is True,
                            delete_extras=bool((strategy or {}).get('one_way_delete_extras')))
    db.add(task)
    db.flush()
    _replace_drama_links(db, sync_task_uid=str(task.uid), drama_task_uids=drama_task_uids)
    return task


def apply_sync_changes(db: Session, task: SyncTask, payload: dict[str, Any]) -> SyncTask:
    """Mutate a row after its owner has authorized the change; the caller owns the transaction."""
    endpoints = (task.source_type, task.source_path, task.target_type, task.target_path)
    previous_mode = task.mode
    if payload.get("name") is not None:
        task.name = str(payload["name"]).strip()
    if payload.get("enabled") is not None:
        task.enabled = bool(payload["enabled"])
    if payload.get("mode") is not None:
        task.mode = _validate_mode(payload["mode"])
    if payload.get("source") is not None:
        task.source_type, task.source_path = validate_endpoint(payload["source"])
    if payload.get("target") is not None:
        task.target_type, task.target_path = validate_endpoint(payload["target"])
    if payload.get("strategy") is not None:
        task.strategy_json = json.dumps(payload["strategy"] or {}, ensure_ascii=False)
    strategy = json.loads(task.strategy_json or '{}')
    changed = endpoints != (task.source_type, task.source_path, task.target_type, task.target_path)
    # A legacy overlapping mirror must still be possible to switch off.
    if task.enabled or changed or previous_mode != task.mode:
        validate_sync_deletions(task, delete_source=strategy.get('delete_source_after_success') is True,
                                delete_extras=bool(strategy.get('one_way_delete_extras')))
    if changed or previous_mode != task.mode:
        db.execute(delete(SyncFileSnapshot).where(SyncFileSnapshot.sync_task_id == task.id))
    if changed or (
        payload.get('strategy') is not None and strategy.get('delete_source_after_success') is not True
    ):
        discard_sync_cleanup(db, task.uid)
    if payload.get("addition") is not None:
        task.addition_json = json.dumps(payload["addition"] or {}, ensure_ascii=False)
    if "drama_task_uids" in payload:
        _replace_drama_links(db, sync_task_uid=str(task.uid), drama_task_uids=payload.get("drama_task_uids"))
    task.updated_at = datetime.now()
    db.flush()
    return task


def normalize_task_uids(value: list[str] | None) -> list[str]:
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
    uids = normalize_task_uids(drama_task_uids)
    _validate_drama_task_uids(db, uids)
    db.query(SyncTaskDramaLink).filter(SyncTaskDramaLink.sync_task_uid == str(sync_task_uid)).delete(synchronize_session=False)
    if uids:
        db.add_all([SyncTaskDramaLink(sync_task_uid=str(sync_task_uid), task_uid=str(uid)) for uid in uids])
    db.flush()
