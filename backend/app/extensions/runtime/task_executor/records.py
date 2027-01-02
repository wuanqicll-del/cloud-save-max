from __future__ import annotations

import json
from datetime import datetime

from app.models.task_execution import TaskExecution


def account_unavailable(db, task_id, started_at, log, run_tree, keep_runtime_tree, persist_execution):
    log.set_stage("select_account")
    log.section("验证账户")
    log.line("FAIL: 没有可用的驱动账号")
    log.set_stage("end")
    execution = TaskExecution(
        task_id=task_id,
        status='failed',
        started_at=started_at,
        finished_at=datetime.now(),
        message='没有可用的驱动账号',
        tree_summary=str(run_tree) if run_tree is not None and run_tree._transfer_count else None,
        stage=log.stage,
        run_log=log.render(),
        adapter_snapshot=json.dumps({}, ensure_ascii=False),
        plugins_snapshot=json.dumps([], ensure_ascii=False),
    )
    execution._tmdb_skips = log.tmdb_skips
    if run_tree is not None:
        execution._has_new_files = bool(run_tree._transfer_count)
        if keep_runtime_tree:
            execution._runtime_tree = run_tree
    if not persist_execution:
        execution.id = 0
        return execution
    db.add(execution)
    db.flush()
    return execution


def record_execution(db, task, task_id, started_at, log, *, status, message, tree_summary, adapter,
                     plugins, source_time_warning, run_tree, keep_runtime_tree, persist_execution, snapshot_row):
    adapter_snapshot = {
        'name': getattr(adapter, 'nickname', ''),
        'drive_type': getattr(adapter, 'DRIVE_TYPE', ''),
        'active': bool(getattr(adapter, 'is_active', False)),
    }
    plugins_snapshot = [
        {
            'plugin_key': item['definition'].plugin_key,
            'enabled': item['config'].enabled,
            'runtime_status': item['config'].runtime_status,
        }
        for item in plugins
    ]
    execution = TaskExecution(
        task_id=task_id,
        status=status,
        started_at=started_at,
        finished_at=datetime.now(),
        tree_summary=tree_summary,
        message=message,
        stage=log.stage,
        run_log=log.render(),
        adapter_snapshot=json.dumps(adapter_snapshot, ensure_ascii=False),
        plugins_snapshot=json.dumps(plugins_snapshot, ensure_ascii=False),
    )
    execution._tmdb_skips = log.tmdb_skips
    execution._tv_skips = log.tv_skips
    execution._suspect_folders = log.suspect_folders
    execution._source_time_warning = source_time_warning
    if run_tree is not None:
        task._runtime_has_new_files = bool(run_tree._transfer_count)
        if keep_runtime_tree:
            task._runtime_tree = run_tree
    if persist_execution:
        db.add(execution)
        db.flush()
        if snapshot_row is not None:
            snapshot_row.task_execution_id = execution.id
            db.flush()
    else:
        execution.id = 0
    setattr(execution, "_has_new_files", bool(getattr(task, "_runtime_has_new_files", False)))
    if keep_runtime_tree:
        setattr(execution, "_runtime_tree", getattr(task, "_runtime_tree", None))
    setattr(execution, "_runtime_task_data", getattr(task, "_runtime_task_data", None))
    setattr(execution, "_runtime_adapter", getattr(task, "_runtime_adapter", None))
    return execution
