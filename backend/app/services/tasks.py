from __future__ import annotations

import json
import logging
import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.core.errors import bad_request, not_found
from app.extensions.runtime.adapter_registry import AdapterRegistry
from app.extensions.runtime.task_executor import TaskExecutor
from app.models.sync_task import SyncTask
from app.models.sync_task_drama_link import SyncTaskDramaLink
from app.models.task import Task
from app.models.task_execution import TaskExecution
from app.services.aggregate_plan import apply_plan, reject_managed_links
from app.services.drama_sizes import size_steps
from app.services.sync_source_cleanup import discard_drama_cleanup

logger = logging.getLogger(__name__)


def _fill_task_filter_year(db: Session, *, addition: dict, tmdb_id: int | None, media_type: str | None) -> dict:
    from app.services.year_filter import latest_tmdb_year, normalize_year, year_filter_enabled

    result = dict(addition)
    result.setdefault("year_filter_enabled", True)
    value = str(result.get("filter_year") or "").strip()
    if value:
        if not normalize_year(value):
            raise bad_request("TASK_FILTER_YEAR_INVALID", "过滤年份必须是 1900–2099 之间的四位年份")
        result["filter_year"] = value
        return result
    if not year_filter_enabled(result) or not tmdb_id or media_type != "tv":
        return result
    try:
        from app.services.tmdb_cache import get_tmdb_detail_cached

        configured, detail, *_ = get_tmdb_detail_cached(db, media_type="tv", tmdb_id=int(tmdb_id))
        year = latest_tmdb_year(detail) if configured and isinstance(detail, dict) else None
        if year:
            result["filter_year"] = year
    except Exception:
        logger.warning("TMDB 年份自动填充失败，保留空年份，等待手动设置")
    return result


def _normalize_uids(value: list[str] | None) -> list[str]:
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


def _validate_sync_task_uids(db: Session, uids: list[str]) -> None:
    if not uids:
        return
    reject_managed_links(db, uids)
    rows = db.execute(select(SyncTask.uid).where(SyncTask.uid.in_(uids))).scalars().all()
    existing = {str(x) for x in rows if x}
    missing = [uid for uid in uids if uid not in existing]
    if missing:
        raise bad_request("TASK_SYNC_TASK_NOT_FOUND", "关联同步任务不存在", detail=",".join(missing[:20]))


def _replace_sync_links_for_drama(db: Session, *, task_uid: str, sync_task_uids: list[str] | None) -> None:
    uids = _normalize_uids(sync_task_uids)
    _validate_sync_task_uids(db, uids)
    db.query(SyncTaskDramaLink).filter(SyncTaskDramaLink.task_uid == str(task_uid)).delete(synchronize_session=False)
    if uids:
        db.add_all([SyncTaskDramaLink(sync_task_uid=str(uid), task_uid=str(task_uid)) for uid in uids])
    db.flush()


def list_tasks(db: Session) -> list[Task]:
    return db.execute(select(Task).options(selectinload(Task.executions)).order_by(Task.id.desc())).scalars().all()


def list_tasks_recent_executions(db: Session, *, limit: int = 3) -> list[Task]:
    tasks = db.execute(select(Task).order_by(Task.id.desc())).scalars().all()
    if not tasks:
        return []

    task_ids = [int(getattr(t, "id", 0) or 0) for t in tasks]
    task_ids = [tid for tid in task_ids if tid > 0]
    if not task_ids or limit <= 0:
        for t in tasks:
            t.executions = []
        return tasks

    rn = (
        select(
            TaskExecution.id.label("id"),
            TaskExecution.task_id.label("task_id"),
            func.row_number()
            .over(partition_by=TaskExecution.task_id, order_by=TaskExecution.started_at.desc())
            .label("rn"),
        )
        .where(TaskExecution.task_id.in_(task_ids))
        .subquery()
    )
    recent_ids = (
        db.execute(select(rn.c.id).where(rn.c.rn <= limit))
        .scalars()
        .all()
    )

    exec_map: dict[int, list[TaskExecution]] = {tid: [] for tid in task_ids}
    if recent_ids:
        executions = (
            db.execute(
                select(TaskExecution)
                .where(TaskExecution.id.in_(recent_ids))
                .order_by(TaskExecution.task_id.asc(), TaskExecution.started_at.desc())
            )
            .scalars()
            .all()
        )
        for ex in executions:
            tid = int(getattr(ex, "task_id", 0) or 0)
            if tid in exec_map:
                exec_map[tid].append(ex)

    for t in tasks:
        tid = int(getattr(t, "id", 0) or 0)
        t.executions = exec_map.get(tid, [])

    return tasks



def get_task(db: Session, task_id: int) -> Task:
    task = db.execute(select(Task).options(selectinload(Task.executions)).where(Task.id == task_id)).scalars().first()
    if task is None:
        raise not_found('TASK_NOT_FOUND', '任务不存在')
    return task


def _validate_aggregate(db, kind, account_name, shareurl, extra):
    if '_aggregate_pending' in extra:
        raise bad_request('AGGREGATE_STATE', '不能手动指定聚合执行状态')
    if not extra.get('aggregate'):
        return False
    from app.models.drive_account import DriveAccount
    quark = extra.get('quark_account_name')
    if kind != 'drama' or not account_name or not quark or not str(extra.get('quark_savepath') or '').strip():
        raise bad_request('AGGREGATE_CONFIG', '请选择 115 和夸克账号及保存目录')
    if shareurl and AdapterRegistry.detect_drive_type(shareurl) not in ('115', 'quark'):
        raise bad_request('AGGREGATE_URL', '聚合追剧仅支持 115 和夸克链接')
    drives = dict(db.execute(select(DriveAccount.name, DriveAccount.drive_type).where(
        DriveAccount.name.in_([account_name, quark]), DriveAccount.enabled.is_(True))).all())
    if drives.get(account_name) != '115' or drives.get(quark) != 'quark':
        raise bad_request('AGGREGATE_ACCOUNTS', '请选择已启用的 115 主账号和夸克补集账号')
    uids = extra.get('aggregate_sync_uids')
    if (not isinstance(uids, list) or len(uids) != 3 or not all(isinstance(x, str) and x for x in uids)
            or len(set(uids)) != 3 or db.scalar(select(func.count(SyncTask.id)).where(
                SyncTask.uid.in_(uids), SyncTask.enabled.is_(True))) != 3):
        raise bad_request('AGGREGATE_SYNC', '请分别选择已启用且不同的下载、上传和入库任务')
    if not extra.get('aggregate_plan'):
        reject_managed_links(db, uids)
    return True


def create_task(db: Session, *, can_write_sync=False, **payload) -> Task:
    drive_type = AdapterRegistry.detect_drive_type(payload['shareurl'])
    extra = payload.get('extra') or {}
    apply_plan(db, extra=extra, old={}, name=payload['taskname'], savepath=payload['savepath'],
               previous_path=None, can_write=can_write_sync)
    aggregate = _validate_aggregate(db, payload.get('task_type'), payload.get('account_name'), payload['shareurl'], payload.get('extra') or {})
    if drive_type is None and not aggregate:
        raise bad_request('TASK_SHAREURL_INVALID', '无法识别的网盘分享链接')
    tmdb_media_type = payload.get("tmdb_media_type")
    if tmdb_media_type is not None:
        tmdb_media_type = str(tmdb_media_type).strip().lower() or None
        if tmdb_media_type is not None and tmdb_media_type not in ("movie", "tv"):
            raise bad_request("TASK_TMDB_MEDIA_TYPE_INVALID", "无效的 TMDB 类型")
    tmdb_id = payload.get("tmdb_id")
    if tmdb_id is not None:
        try:
            tmdb_id = int(tmdb_id)
        except Exception:
            raise bad_request("TASK_TMDB_ID_INVALID", "无效的 TMDB ID")
        if tmdb_id <= 0:
            raise bad_request("TASK_TMDB_ID_INVALID", "无效的 TMDB ID")
    addition = payload.get("addition") or {}
    if payload.get("task_type") == "drama":
        size_steps(addition.get('min_size'))
        addition = _fill_task_filter_year(db, addition=addition, tmdb_id=tmdb_id, media_type=tmdb_media_type)
    task = Task(
        task_uid=payload.get('task_uid') or uuid.uuid4().hex,
        task_type=payload.get('task_type') or 'generic',
        taskname=payload['taskname'],
        shareurl=payload['shareurl'],
        savepath=payload['savepath'],
        pattern=payload.get('pattern'),
        replace=payload.get('replace'),
        ignore_extension=payload.get('ignore_extension', False),
        account_name=payload.get('account_name'),
        tmdb_id=tmdb_id,
        tmdb_media_type=tmdb_media_type,
        enabled=payload.get('enabled', True),
        addition_json=json.dumps(addition, ensure_ascii=False),
        extra_json=json.dumps(payload.get('extra') or {}, ensure_ascii=False),
    )
    db.add(task)
    db.flush()
    sync_task_uids = payload.get("sync_task_uids")
    if str(getattr(task, "task_type", "") or "") == "drama":
        if sync_task_uids is not None:
            _replace_sync_links_for_drama(db, task_uid=str(task.task_uid), sync_task_uids=sync_task_uids)
    else:
        if _normalize_uids(sync_task_uids):
            raise bad_request("TASK_SYNC_LINK_NOT_ALLOWED", "仅追剧任务可关联同步任务")
    return task


def update_task(db: Session, task_id: int, *, can_write_sync=False, **payload) -> Task:
    task = get_task(db, task_id)
    previous_path = task.savepath
    old_extra = json.loads(task.extra_json or '{}')
    pending = old_extra.get('_aggregate_pending')
    if pending and pending.get('status') == 'running':
        raise bad_request('AGGREGATE_BUSY', '聚合任务正在运行，结束后再编辑')
    if pending and any(payload.get(field, getattr(task, field)) != getattr(task, field) for field in ('account_name', 'savepath')):
        raise bad_request('AGGREGATE_PENDING', '待重试期间不能变更 115 账号和保存目录')
    sync_task_uids_present = "sync_task_uids" in payload
    sync_task_uids = payload.get("sync_task_uids") if sync_task_uids_present else None
    clearable_fields = {'pattern', 'replace', 'account_name', 'tmdb_id', 'tmdb_media_type'}
    for key in [
        'task_type',
        'taskname',
        'shareurl',
        'savepath',
        'pattern',
        'replace',
        'ignore_extension',
        'account_name',
        'tmdb_id',
        'tmdb_media_type',
        'enabled',
    ]:
        if key not in payload:
            continue
        if key in clearable_fields:
            value = payload[key]
            if key == "tmdb_media_type":
                if isinstance(value, str) and not value.strip():
                    value = None
                if value is not None:
                    value = str(value).strip().lower() or None
                if value is not None and value not in ("movie", "tv"):
                    raise bad_request("TASK_TMDB_MEDIA_TYPE_INVALID", "无效的 TMDB 类型")
            if key == "tmdb_id":
                if value in ("", 0):
                    value = None
                if value is not None:
                    try:
                        value = int(value)
                    except Exception:
                        raise bad_request("TASK_TMDB_ID_INVALID", "无效的 TMDB ID")
                    if value <= 0:
                        raise bad_request("TASK_TMDB_ID_INVALID", "无效的 TMDB ID")
            if isinstance(value, str) and not value.strip():
                value = None
            setattr(task, key, value)
            continue
        if payload[key] is not None:
            setattr(task, key, payload[key])
    if str(getattr(task, "task_type", "")) == "drama":
        addition = payload.get("addition")
        if addition is None:
            addition = json.loads(task.addition_json or "{}")
        payload["addition"] = _fill_task_filter_year(
            db, addition=addition, tmdb_id=task.tmdb_id, media_type=task.tmdb_media_type,
        )
    if payload.get('addition') is not None:
        if task.task_type == 'drama':
            size_steps(payload['addition'].get('min_size'))
        task.addition_json = json.dumps(payload['addition'], ensure_ascii=False)
    extra = dict(payload['extra'] if payload.get('extra') is not None else old_extra)
    if payload.get('extra') is None:
        extra.pop('_aggregate_pending', None)
    apply_plan(db, extra=extra, old=old_extra, name=task.taskname, savepath=task.savepath,
               previous_path=previous_path, can_write=can_write_sync)
    aggregate = _validate_aggregate(db, task.task_type, task.account_name, task.shareurl, extra)
    if old_extra.get('aggregate') and not aggregate and not AdapterRegistry.detect_drive_type(task.shareurl):
        raise bad_request('TASK_SHAREURL_INVALID', '普通追剧需要有效的分享链接')
    if pending:
        if not aggregate or any(extra.get(k) != old_extra.get(k) for k in ('quark_account_name', 'quark_savepath', 'aggregate_sync_uids')):
            raise bad_request('AGGREGATE_PENDING', '请先完成待重试的聚合同步')
        extra['_aggregate_pending'] = pending
    if payload.get('extra') is not None or extra != old_extra:
        task.extra_json = json.dumps(extra, ensure_ascii=False)
    if "shareurl" in payload:
        new_shareurl = str(getattr(task, "shareurl", "") or "").strip()

    if "task_type" in payload and str(getattr(task, "task_type", "") or "") != "drama":
        db.query(SyncTaskDramaLink).filter(SyncTaskDramaLink.task_uid == str(task.task_uid)).delete(synchronize_session=False)
        if _normalize_uids(sync_task_uids):
            raise bad_request("TASK_SYNC_LINK_NOT_ALLOWED", "仅追剧任务可关联同步任务")

    if sync_task_uids_present:
        if str(getattr(task, "task_type", "") or "") != "drama":
            if _normalize_uids(sync_task_uids):
                raise bad_request("TASK_SYNC_LINK_NOT_ALLOWED", "仅追剧任务可关联同步任务")
        else:
            _replace_sync_links_for_drama(db, task_uid=str(task.task_uid), sync_task_uids=sync_task_uids)
    db.flush()
    return task


def set_task_enabled(db: Session, task_id: int, enabled: bool) -> Task:
    task = get_task(db, task_id)
    task.enabled = enabled
    return task


def delete_task(db: Session, task_id: int) -> None:
    task = get_task(db, task_id)
    if (json.loads(task.extra_json or '{}').get('_aggregate_pending') or {}).get('status') == 'running':
        raise bad_request('AGGREGATE_BUSY', '聚合任务正在运行，结束后再删除')
    discard_drama_cleanup(db, task.task_uid)
    db.query(SyncTaskDramaLink).filter(SyncTaskDramaLink.task_uid == str(task.task_uid)).delete(synchronize_session=False)
    db.delete(task)
    db.flush()


def run_task(db: Session, task_id: int):
    task = get_task(db, task_id)
    executor = TaskExecutor(db)
    execution = executor.run_task(task)
    db.flush()
    return execution
