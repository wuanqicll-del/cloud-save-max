"""An aggregate owns one plan; stage IDs keep histories, locks and cleanup queues stable."""
from __future__ import annotations

import json
import posixpath
from itertools import combinations
from typing import Literal

from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import select

from app.core.errors import bad_request, forbidden
from app.models.sync_task import SyncTask
from app.models.task import Task
from app.schemas.openlist_settings import AggregateDefaults
from app.schemas.sync_task import SyncStrategy
from app.services.sync.task_writes import apply_sync_changes, create_sync_task


PathKey = Literal['quark', 'transit', 'drive115', 'library_source', 'library_target']
STEPS = (('下载', 'quark', 'transit'), ('上传', 'transit', 'drive115'), ('入库', 'library_source', 'library_target'))


class AggregatePlan(BaseModel):
    defaults: AggregateDefaults
    overrides: dict[PathKey, str] = Field(default_factory=dict)
    strategies: list[SyncStrategy] = Field(min_length=3, max_length=3)


def _path(value: str) -> str:
    value = value.strip() if isinstance(value, str) else ''
    if (not value.startswith('/') or set(value.split('/')) & {'.', '..'} or '\\' in value
            or any(ord(c) < 32 or ord(c) == 127 for c in value)):
        raise bad_request('AGGREGATE_PATH', '聚合同步目录不能为空或包含相对路径')
    return posixpath.normpath('/' + value.lstrip('/'))


def resolve_paths(plan, quark, savepath):
    paths = {}
    for key in ('quark', 'transit', 'drive115', 'library_source', 'library_target'):
        prefix = getattr(plan.defaults, key)
        if key in plan.overrides:
            path = _path(plan.overrides[key])
            plan.overrides[key] = path
        elif key == 'library_source' and not prefix:
            path = paths['drive115']
        else:
            if not prefix:
                raise bad_request('AGGREGATE_PREFIX', '请在 OpenList 设置中补全目录头，或手动指定完整路径')
            suffix = _path(quark if key == 'quark' else savepath)
            if suffix == '/':
                raise bad_request('AGGREGATE_ROOT', '请为聚合任务选择具体保存目录')
            path = _path(prefix).rstrip('/') + suffix
        if path == '/':
            raise bad_request('AGGREGATE_ROOT', '聚合同步不能使用根目录')
        paths[key] = path
    for a, b in combinations(paths, 2):
        pair = [paths[a].casefold(), paths[b].casefold()]
        if (a, b) == ('drive115', 'library_source') and pair[0] == pair[1]:
            continue
        if posixpath.commonpath(pair) in pair:
            raise bad_request('AGGREGATE_OVERLAP', '聚合同步目录不能相同或相互包含，请检查中转和入库目录')
    return paths


def queue_version(state):
    if state and state.get('status') == 'running' and state.get('queued'):
        return state.get('attempt_id')
    return None


def reset_version(state):
    if state and state.get('status') in ('failed', 'waiting'):
        # Checkpoints saved before attempt IDs were introduced remain resettable until retried.
        return state.get('attempt_id') or 'legacy'
    return None


def aggregate_roles(db):
    roles = {}
    for task_id, name, enabled, raw in db.execute(select(Task.id, Task.taskname, Task.enabled, Task.extra_json).where(
            Task.extra_json.contains('"aggregate_sync_uids"'))):
        extra = json.loads(raw)
        if not extra.get('aggregate'):
            continue
        pending = extra.get('_aggregate_pending') or {}
        for index, uid in enumerate((extra.get('aggregate_sync_uids') or [])[:3]):
            roles.setdefault(uid, []).append(dict(task_id=task_id, name=name, index=index,
                managed=bool(extra.get('aggregate_plan')), paused=bool(extra.get('aggregate_sync_paused')),
                enabled=enabled, stage=pending.get('stage'), status=pending.get('status'), message=pending.get('message'),
                execution_id=pending.get('execution_id') if pending.get('status') == 'running' and not pending.get('queued') else None,
                reset_version=reset_version(pending), queue_version=queue_version(pending)))
    return roles


def reject_managed_links(db, uids):
    if uids:
        roles = aggregate_roles(db)
        if any(r['managed'] for uid in uids for r in roles.get(uid, [])):
            raise bad_request('AGGREGATE_OWNED', '聚合同步的内部阶段不能单独关联其他任务')


def apply_plan(db, *, extra, old, name, savepath, previous_path, can_write):
    previous = old.get('aggregate_plan') if old.get('aggregate') else None
    previous_ids = old.get('aggregate_sync_uids') or []
    if not extra.get('aggregate'):
        if previous and not can_write:
            raise forbidden('AUTH_FORBIDDEN', '解除聚合同步需要同步编辑权限')
        for key in ('aggregate_plan', 'aggregate_sync_uids', 'aggregate_sync_paused'):
            extra.pop(key, None)
        return
    if old.get('aggregate_sync_paused'):
        extra['aggregate_sync_paused'] = True
    else:
        extra.pop('aggregate_sync_paused', None)
    if previous:
        if extra.get('aggregate_sync_uids', previous_ids) != previous_ids:
            raise bad_request('AGGREGATE_OWNED', '不能替换聚合内部阶段')
        extra['aggregate_sync_uids'] = previous_ids
        extra.setdefault('aggregate_plan', previous)
        if not extra['aggregate_plan']:
            raise bad_request('AGGREGATE_PLAN', '聚合同步配置不能为空')
        if (extra['aggregate_plan'] == previous and savepath == previous_path
                and extra.get('quark_savepath') == old.get('quark_savepath')):
            return
    elif 'aggregate_plan' not in extra:
        return
    if not can_write:
        raise forbidden('AUTH_FORBIDDEN', '创建或修改聚合同步需要同步编辑权限')
    if old.get('_aggregate_pending'):
        raise bad_request('AGGREGATE_PENDING', '请先完成待续接的聚合同步再修改配置')
    try:
        plan = AggregatePlan.model_validate(extra['aggregate_plan'])
    except ValidationError as exc:
        raise bad_request('AGGREGATE_PLAN', '请检查聚合目录和三步同步策略') from exc
    paths = resolve_paths(plan, extra.get('quark_savepath') or '', savepath)
    existing = {}
    if previous:
        existing = {s.uid: s for s in db.scalars(select(SyncTask).where(SyncTask.uid.in_(previous_ids)))}
        if len(existing) != 3:
            raise bad_request('AGGREGATE_MISSING', '聚合同步阶段缺失，请检查关联')
    uids = []
    for index, (label, source, target) in enumerate(STEPS):
        payload = dict(name=f'{name} - {label}', mode='one_way', strategy=plan.strategies[index].model_dump(),
                       source={'type': 'openlist', 'path': paths[source]}, target={'type': 'openlist', 'path': paths[target]})
        if previous:
            row = apply_sync_changes(db, existing[previous_ids[index]], payload)
        else:
            row = create_sync_task(db, enabled=True, **payload)
        uids.append(row.uid)
    extra.update(aggregate_sync_uids=uids, aggregate_plan=plan.model_dump())


def stage_for_edit(db, uid):
    for role in aggregate_roles(db).get(uid, []):
        if role['managed']:
            return role
        owner = db.get(Task, role['task_id'])
        if json.loads(owner.extra_json).get('_aggregate_pending'):
            raise bad_request('AGGREGATE_PENDING', '请先完成待续接的聚合同步再编辑')
    return None


def edit_stage(db, task, role, payload):
    owner = db.get(Task, role['task_id'])
    extra = json.loads(owner.extra_json)
    if extra.get('_aggregate_pending'):
        raise bad_request('AGGREGATE_PENDING', '请先完成待续接的聚合同步再编辑')
    if (payload.get('mode', task.mode) != 'one_way' or payload.get('drama_task_uids')
            or payload.get('enabled', task.enabled) != task.enabled):
        raise bad_request('AGGREGATE_OWNED', '请在聚合卡片统一管理三个阶段')
    index = role['index']
    draft = json.loads(owner.extra_json)
    plan = draft['aggregate_plan']
    for side, key in zip(('source', 'target'), STEPS[index][1:]):
        ep = payload.get(side)
        if ep is not None:
            if ep['type'] != 'openlist':
                raise bad_request('AGGREGATE_ENDPOINT', '聚合同步仅支持 OpenList 端点')
            if _path(ep['path']) != getattr(task, side + '_path'):
                plan['overrides'][key] = ep['path']
    if payload.get('strategy') is not None:
        plan['strategies'][index].update(payload['strategy'])
    apply_plan(db, extra=draft, old=extra, name=owner.taskname, savepath=owner.savepath,
               previous_path=owner.savepath, can_write=True)
    if payload.get('addition') is not None:
        task.addition_json = json.dumps(payload['addition'], ensure_ascii=False)
    owner.extra_json = json.dumps(draft, ensure_ascii=False)
    db.flush()
    return task
