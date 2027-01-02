"""Persist only the active aggregate batch; ordinary sync associations stay independent."""
from __future__ import annotations

import json
import logging
from concurrent.futures import ThreadPoolExecutor
from pathlib import PurePosixPath
from threading import Lock
from time import monotonic
from uuid import uuid4

from sqlalchemy import select, update

from app.core.errors import bad_request
from app.db.session import SessionLocal
from app.extensions.runtime.account_manager import DatabaseAccountManager
from app.extensions.runtime.execution_log import ExecutionLog
from app.extensions.runtime.sync_executor import (
    Endpoint, SyncExecutor, copy_task_lists, copy_task_name, get_openlist_task_outcome, missing_copy_task, retry_sync_write,
)
from app.models.sync_execution import SyncExecution
from app.models.sync_execution_file import SyncExecutionFile
from app.models.sync_task import SyncTask
from app.models.sync_task_lock import SyncTaskLock
from app.models.task import Task
from app.services.aggregate.history import finish_sync_history, start_sync_history
from app.services.aggregate.plan import queue_version, reset_version
from app.services.notifications.sender import send_runtime
from app.services.notifications.task_notify import DRAMA_NOTIFY_TITLE, aggregate_failure
from app.services.drama.snapshots import capture_and_upsert_snapshot


_STAGES = ('download', 'upload', 'library')
_LABELS = {'download': '下载', 'upload': '上传', 'library': '入库'}
_KEY = '_aggregate_pending'
_pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix='drama-sync')
_refresh_pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix='drama-progress')
logger = logging.getLogger(__name__)


def claim(db, task, *, queued=False):
    raw = task.extra_json
    extra = json.loads(raw)
    if extra.get('aggregate_sync_paused'):
        return None
    state = extra.setdefault(_KEY, {'stage': 'transfer', 'files': {}, 'primary': []})
    if state.get('status') == 'running':
        return None
    state.pop('drama_execution_id', None)
    state.update(status='running', message='', attempt_id=uuid4().hex)
    if queued:
        state['queued'] = True
    # The compare-and-set covers manual and scheduled starts racing on the same row.
    changed = db.execute(update(Task).where(Task.id == task.id, Task.extra_json == raw, Task.enabled.is_(True))
                         .values(extra_json=json.dumps(extra, ensure_ascii=False))).rowcount
    if changed and queued:
        start_sync_history(db, task.id, state)
        checkpoint(db, task, state)
    else:
        db.commit()
    return state if changed else None


def checkpoint(db, task, state):
    extra = json.loads(task.extra_json)
    if state is None:
        extra.pop(_KEY, None)
    else:
        extra[_KEY] = state
    task.extra_json = json.dumps(extra, ensure_ascii=False)
    db.commit()


def finish_batch(db, task, state=None):
    extra = json.loads(task.extra_json)
    if extra.get('allow_once'):
        task.enabled = False
    if state is not None:
        finish_sync_history(db, task.id, state, 'success', '聚合追剧全部完成，入库同步成功')
    checkpoint(db, task, None)


def recover_interrupted(db):
    rows = db.execute(select(Task.id, Task.extra_json).where(Task.extra_json.contains('"_aggregate_pending"')))
    for task_id, raw in rows.all():
        extra = json.loads(raw)
        state = extra.get(_KEY)
        if state and state.get('status') == 'running':
            state.pop('queued', None)
            state.update(status='waiting', message='服务重启，下次执行时核对并续接')
            finish_sync_history(db, task_id, state, 'aborted', state['message'])
            db.execute(update(Task).where(Task.id == task_id).values(extra_json=json.dumps(extra, ensure_ascii=False)))


def public_progress(db, state):
    if not state:
        return None
    stage = state['stage']
    expected = state['files'] if stage in ('download', 'upload') else {}
    done, total = 0, len(expected)
    queued = bool(queue_version(state))
    if not queued and (execution_id := state.get('execution_id')):
        if expected:
            rows = db.execute(select(SyncExecutionFile.path, SyncExecutionFile.status).where(
                SyncExecutionFile.sync_execution_id == execution_id, SyncExecutionFile.action == 'copy'))
            done = len({PurePosixPath(p).name for p, s in rows if s in ('success', 'skipped')} & expected.keys())
        else:
            stats = json.loads(db.scalar(select(SyncExecution.stats_json).where(SyncExecution.id == execution_id)) or '{}')
            total = int(stats.get('total_files') or 0)
            done = int(stats.get('copied_files') or 0) + int(stats.get('skipped_files') or 0)
    return dict(stage=stage, status=state['status'], done=done, total=total, message=state.get('message', ''),
                reset_version=reset_version(state), queued=queued)


def _read_primary(db, task, adapter=None):
    if adapter is None:
        manager = DatabaseAccountManager(db)
        data = {'account_name': task.account_name, 'shareurl': ''}
        manager.init_for_tasks([data])
        adapter = manager.get_adapter_for_task(data)
    if not adapter or adapter.DRIVE_TYPE != '115' or getattr(adapter, 'account_name', '') != task.account_name:
        raise RuntimeError('无法使用指定的 115 账号')
    snapshot = capture_and_upsert_snapshot(db, task_uid=task.task_uid, savepath=task.savepath,
                                           adapter=adapter, account_name=task.account_name)
    if snapshot is None:
        raise RuntimeError('未能确认 115 保存目录')
    return snapshot


def primary_snapshot(db, task, adapter=None):
    snapshot = _read_primary(db, task, adapter)
    db.commit()
    return snapshot


def has_batch(expected, actual):
    return all(name in actual and (not size or size == actual[name]) for name, size in expected.items())


def _verify(db, task, sync, executor, state, progress):
    if state['stage'] == 'library':
        return
    if state['stage'] == 'download':
        target = Endpoint(type=sync.target_type, path=sync.target_path)
        strategy = executor.load_strategy(sync, override={'force_refresh': True})
        files = executor.scan_endpoint(target, strategy=strategy, manifest=state['files'])
        actual = {p: f.size for p, f in files.items() if not f.is_dir}
    else:
        snapshot = primary_snapshot(db, task)
        actual = {f['file_name']: f.get('size') for f in json.loads(snapshot.files_json)}
        if not has_batch(state['files'], actual):
            return False
        from app.services.drama.progress import update_file_min_date

        source = state.get('last_source')
        if source:
            if (source['season'], source['episode']) != (snapshot.saved_latest_season, snapshot.saved_latest_episode):
                return True
        elif snapshot.saved_latest_name not in state['files']:
            return True
        warning = update_file_min_date(db, task, snapshot, logger.info, progress, (source or {}).get('day', ''))
        if warning:
            try:
                send_runtime(db, DRAMA_NOTIFY_TITLE, warning)
            except Exception:
                logger.warning('聚合追剧源文件时间提醒发送失败 task_id=%s', task.id, exc_info=True)
        return True
    return has_batch(state['files'], actual)


def remote_pending(executor, ids, *, resume=None, reset=False):
    if not ids:
        return False
    client = executor.openlist_client()
    missing = set()
    for tid in ids:
        try:
            info = client.task_info('copy', tid).get('data')
        except Exception as exc:
            if (resume or reset) and missing_copy_task(exc):
                missing.add(tid)
                continue
            if reset:
                raise
            rows = client.task_done('copy').get('data') or []
            if isinstance(rows, dict):
                rows = rows.get('tasks') or rows.get('items') or rows.get('content') or []
            info = next((r for r in rows if str(r.get('id')) == tid), None)
        if (not info or str(info.get('id', tid)) != tid
                or get_openlist_task_outcome(info) not in ('success', 'failed')):
            return True
    if missing:
        listed = copy_task_lists(client, missing)
        if any(get_openlist_task_outcome(row) not in ('success', 'failed') for row in listed.values()):
            return True
        missing.difference_update(listed)
        # Reset only abandons the batch. Resuming still requires proof of delivery.
        if missing and resume:
            resume(missing)
    return False


def _verify_lost_receipts(db, executor, sync, previous, state, missing):
    if not previous or previous.sync_task_id != sync.id or sync.target_type != 'openlist':
        raise RuntimeError('无法确认上次复制的目标目录')
    manifest = state['files']
    target = Endpoint(sync.target_type, sync.target_path)
    prefix = '/' + target.path.strip('/')
    rows = db.execute(select(SyncExecutionFile.path, SyncExecutionFile.size).where(
        SyncExecutionFile.sync_execution_id == previous.id, SyncExecutionFile.action == 'copy',
        SyncExecutionFile.status.in_(('success', 'syncing', 'aborted', 'failed', 'skipped'))))
    submitted = {PurePosixPath(path).name for path, size in rows if str(PurePosixPath(path).parent) == prefix
                 and size and manifest.get(PurePosixPath(path).name) == size}
    mapping = state.get('copy_names')
    if mapping is None:
        # Legacy batches only persisted IDs. Require every submitted file, never infer order.
        names = submitted
        if len(names) != len(state['copy_ids']):
            raise RuntimeError('无法唯一确认上次提交的文件范围')
    else:
        names = {mapping.get(tid) for tid in missing}
        if len(names) != len(missing) or not names <= submitted:
            raise RuntimeError('无法核实丢失回执对应的文件')
    strategy = executor.load_strategy(sync, override={'force_refresh': True})
    executor.verify_received(target, names, manifest, strategy)


def reset_pending(db, task, version):
    raw = task.extra_json
    extra = json.loads(raw or '{}')
    state = extra.get(_KEY)
    if not extra.get('aggregate') or not version or reset_version(state) != version:
        raise bad_request('AGGREGATE_CHANGED', '当前批次已变化或不可重置，请刷新后确认')

    try:
        pending = remote_pending(SyncExecutor(db), state.get('copy_ids'), reset=True)
    except Exception as exc:
        raise bad_request('AGGREGATE_REMOTE_UNKNOWN', '无法确认 OpenList 复制状态，已保留进度，请稍后重试') from exc
    if pending:
        raise bad_request('AGGREGATE_REMOTE_BUSY', 'OpenList 复制尚未确认结束，暂不能重置')

    # Check the original checkpoint and all linked stages in the same write, after the remote lookup.
    linked = select(SyncTask.id).where(SyncTask.uid.in_(extra.get('aggregate_sync_uids') or []))
    locked = select(SyncTaskLock.sync_task_id).where(SyncTaskLock.sync_task_id.in_(linked)).exists()
    running = select(SyncExecution.id).where(SyncExecution.sync_task_id.in_(linked), SyncExecution.status == 'running').exists()
    extra.pop(_KEY)
    changed = db.execute(update(Task).where(Task.id == task.id, Task.extra_json == raw, ~locked, ~running)
                         .values(extra_json=json.dumps(extra, ensure_ascii=False))
                         .execution_options(synchronize_session=False)).rowcount
    if not changed:
        raise bad_request('AGGREGATE_BUSY', '关联同步正在运行或进度已变化，请刷新后重试')


def submit(task_id, version, *, notify_failure=True, progress=None):
    try:
        _pool.submit(_run, task_id, version, notify_failure=notify_failure, progress=progress)
        return True
    except Exception:
        logger.exception('聚合同步提交失败 task_id=%s', task_id)
        _fail_queue(task_id, version, notify_failure)
        return False


def _fail_queue(task_id, version, notify_failure):
    message = '后台同步未能启动，进度已保留，请重试'
    with SessionLocal() as db:
        title = None

        def fail():
            nonlocal title
            task = db.get(Task, task_id)
            if task and leave_queue(db, task, version, cancel=False, error=message):
                name = task.taskname
                db.commit()
                title = name

        try:
            retry_sync_write(db, fail)
            if title and notify_failure:
                send_runtime(db, DRAMA_NOTIFY_TITLE, aggregate_failure(title, '排队', message))
        except Exception:
            logger.exception('聚合排队异常收尾失败 task_id=%s', task_id)


def leave_queue(db, task, version, *, cancel, error=None):
    """Only one of a worker and a stop request may take this exact queued attempt."""
    raw = task.extra_json
    extra = json.loads(raw or '{}')
    state = extra.get(_KEY)
    if not extra.get('aggregate') or not version or queue_version(state) != version:
        return None
    state.pop('queued')
    if cancel:
        state.update(status='waiting', message='已停止排队，保留进度，下次执行时续接')
    elif error:
        state.update(status='failed', message=error)
    changed = db.execute(update(Task).where(Task.id == task.id, Task.extra_json == raw)
                          .values(extra_json=json.dumps(extra, ensure_ascii=False))).rowcount
    if changed and (cancel or error):
        finish_sync_history(db, task.id, state, 'aborted' if cancel else 'failed', state['message'])
    return extra if changed else None


def _run(task_id, version, *, notify_failure=True, progress=None):
    with SessionLocal() as db:
        task = extra = None

        def take_queue():
            nonlocal task, extra
            task = db.get(Task, task_id)
            extra = leave_queue(db, task, version, cancel=False) if task else None
            if extra is not None:
                db.commit()

        try:
            retry_sync_write(db, take_queue)
        except Exception:
            db.rollback()
            logger.exception('聚合同步领取失败 task_id=%s', task_id)
            _fail_queue(task_id, version, notify_failure)
            return
        if extra is None:
            return
        state = extra[_KEY]

        def started(execution):
            state.update(execution_id=execution.id, copy_ids=[])
            state.pop('copy_names', None)
            checkpoint(db, task, state)

        def submitted(_client, tasks):
            state['copy_ids'].extend(str(t['id']) for t in tasks if isinstance(t, dict) and t.get('id'))
            if state['stage'] in ('download', 'upload'):
                state.setdefault('copy_names', {}).update({str(t['id']): copy_task_name(t) for t in tasks if t.get('id')})
            checkpoint(db, task, state)

        last_refresh = 0.0
        refresh = None
        refresh_lock = Lock()
        refreshing = True

        def refresh_progress():
            try:
                with SessionLocal() as reader:
                    _read_primary(reader, reader.get(Task, task_id))
                    # A late progress read must not overwrite the final verified snapshot.
                    with refresh_lock:
                        if refreshing:
                            reader.commit()
            except Exception:
                logger.warning('上传中暂未能刷新 115 进度 task_id=%s', task_id)

        def uploaded(payload):
            nonlocal last_refresh, refresh
            event = payload.get('event') or {}
            if event.get('status') != 'success' or event.get('action') != 'copy':
                return
            if PurePosixPath(event.get('path', '')).name not in state['files'] or monotonic() - last_refresh < 30:
                return
            if refresh is None or refresh.done():
                last_refresh = monotonic()
                refresh = _refresh_pool.submit(refresh_progress)

        stopped = False
        try:
            if progress is None and state['stage'] != 'library':
                from app.services.drama.progress import load_aired_progress
                progress = load_aired_progress(db, task)
            while True:
                stage = state['stage']
                index = _STAGES.index(stage)
                if state.get('sync_only') or (index < 2 and not state.get('files')):
                    raise RuntimeError('没有可用的追剧转存清单，请重置进度后重新执行追剧')
                uid = extra['aggregate_sync_uids'][index]
                sync = db.scalar(select(SyncTask).where(SyncTask.uid == uid, SyncTask.enabled.is_(True)))
                if not sync:
                    raise RuntimeError('关联同步任务不存在或已禁用')
                executor = SyncExecutor(db)
                previous = db.get(SyncExecution, state['execution_id']) if state.get('execution_id') else None
                complete = (previous and previous.sync_task_id == sync.id and previous.status == 'success'
                            and not json.loads(previous.stats_json or '{}').get('failed_files'))
                def reconcile(missing):
                    _verify_lost_receipts(db, executor, sync, previous, state, missing)

                if (previous and previous.status == 'running') or (not complete and remote_pending(
                        executor, state.get('copy_ids'), resume=reconcile if index < 2 else None)):
                    state.update(status='waiting', message='等待上次同步确认结束')
                    finish_sync_history(db, task_id, state, 'skipped', state['message'])
                    checkpoint(db, task, state)
                    return
                # Reconcile a committed result after a restart, without submitting it twice.
                if not complete or (index < 2 and not _verify(db, task, sync, executor, state, progress)):
                    try:
                        result = executor.run_sync_task(sync, on_started=started, on_copy_tasks=submitted, notify_failure=False,
                                                        drama_uids=[task.task_uid], aggregate_batch=state,
                                                        log=ExecutionLog(emit_progress=uploaded if stage == 'upload' else None),
                                                        strategy_override={'force_refresh': True})
                    finally:
                        if stage == 'upload':
                            with refresh_lock:
                                refreshing = False
                    stopped = result.status == 'aborted'
                    if result.status != 'success' or json.loads(result.stats_json or '{}').get('failed_files'):
                        raise RuntimeError(result.message or '同步未成功')
                    state.pop('copy_ids', None)
                    state.pop('copy_names', None)
                    if index < 2 and not _verify(db, task, sync, executor, state, progress):
                        raise RuntimeError('目标目录未完整收到本批文件，已停止后续步骤')
                if stage == 'library':
                    finish_batch(db, task, state)
                    return
                state.update(stage=_STAGES[index + 1], execution_id=None, copy_ids=[])
                state.pop('copy_names', None)
                checkpoint(db, task, state)
        except Exception as exc:
            db.rollback()
            logger.warning('聚合同步暂停 task_id=%s stage=%s: %s', task_id, state['stage'], exc)
            if state['stage'] == 'upload':
                try:
                    primary_snapshot(db, task)
                except Exception:
                    db.rollback()
            label = _LABELS.get(state['stage'], '同步')
            reason = str(getattr(exc, 'message', None) or exc).strip() or type(exc).__name__
            if stopped:
                state.update(status='waiting', message='已手动停止，下次执行时核对并续接')
            else:
                state.update(status='failed', message='本阶段未完成，下次执行时重试')

            def save_interruption():
                current = json.loads(task.extra_json or '{}').get(_KEY) or {}
                if current.get('attempt_id') == version and current.get('status') == 'running':
                    finish_sync_history(db, task_id, state, 'aborted' if stopped else 'failed',
                                        state['message'] if stopped else f'{label}失败：{reason}')
                    checkpoint(db, task, state)

            retry_sync_write(db, save_interruption)
            if notify_failure and not stopped:
                try:
                    content = aggregate_failure(task.taskname, label, reason)
                    send_runtime(db, DRAMA_NOTIFY_TITLE, content + '\n后续处理：流程已暂停，下次执行时核对并续接')
                except Exception:
                    logger.exception('聚合异常通知发送失败 task_id=%s', task_id)
            return
