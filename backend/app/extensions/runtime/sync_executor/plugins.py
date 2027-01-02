from __future__ import annotations

import json
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session
from treelib import Tree

from app.extensions.runtime.execution_log import ExecutionLog
from app.extensions.runtime.plugin_hooks import PluginHookRunner
from app.extensions.runtime.sync_plugin_loader import sync_sync_plugin_definitions
from app.extensions.runtime.sync_plugin_registry import SyncPluginRegistry
from app.models.sync_execution import SyncExecution
from app.models.sync_execution_file import SyncExecutionFile
from app.models.sync_task import SyncTask

from .endpoints import SyncSpec


def _task_data(task: SyncTask, spec: SyncSpec, execution: SyncExecution, stats: dict[str, Any]) -> dict[str, Any]:
    source, target, mode, strategy = spec.source, spec.target, spec.mode, spec.strategy
    addition = {}
    raw_addition = getattr(task, "addition_json", None)
    if raw_addition:
        try:
            parsed = json.loads(raw_addition)
        except Exception:
            parsed = None
        if isinstance(parsed, dict):
            addition = parsed

    return {
        "uid": str(getattr(task, "uid", "") or ""),
        "name": str(getattr(task, "name", "") or ""),
        "enabled": bool(getattr(task, "enabled", True)),
        "source": {"type": source.type, "path": source.path},
        "target": {"type": target.type, "path": target.path},
        "mode": str(mode),
        "strategy": {
            "overwrite": bool(strategy.overwrite),
            "one_way_delete_extras": bool(strategy.one_way_delete_extras),
            "force_refresh": bool(strategy.force_refresh),
            "concurrency": int(strategy.concurrency),
            "request_interval_seconds": float(strategy.request_interval_seconds),
            "openlist_copy_batch_size": int(strategy.openlist_copy_batch_size),
        },
        "addition": addition,
        "execution_id": int(getattr(execution, "id", 0) or 0),
        "stats": stats,
    }


def _sync_tree(db: Session, sync_task_data: dict[str, Any], execution: SyncExecution) -> Tree:
    sync_tree = Tree()
    sync_tree.create_node(
        str(sync_task_data.get("name") or "sync"),
        "root",
        data={"type": "sync_task", "uid": sync_task_data.get("uid")},
    )
    file_rows_for_tree = db.execute(
        select(SyncExecutionFile.path, SyncExecutionFile.action, SyncExecutionFile.status,
               SyncExecutionFile.size, SyncExecutionFile.message)
        .where(SyncExecutionFile.sync_execution_id == int(execution.id))
        .order_by(SyncExecutionFile.path.asc())
        .limit(5000)
    )
    for row in file_rows_for_tree:
        p = str(getattr(row, "path", "") or "").strip()
        if not p:
            continue
        segments = [s for s in p.strip("/").split("/") if s]
        parent = "root"
        cur = ""
        for seg in segments[:-1]:
            cur = f"{cur}/{seg}" if cur else seg
            if not sync_tree.contains(cur):
                sync_tree.create_node(seg, cur, parent=parent, data={"is_dir": True, "path": cur})
            parent = cur
        leaf_id = f"{cur}/{segments[-1]}" if segments else p
        if not sync_tree.contains(leaf_id):
            sync_tree.create_node(
                segments[-1] if segments else p,
                leaf_id,
                parent=parent,
                data={
                    "path": p,
                    "action": getattr(row, "action", None),
                    "status": getattr(row, "status", None),
                    "size": getattr(row, "size", None),
                    "message": getattr(row, "message", None),
                    "is_dir": False,
                },
            )
    return sync_tree


def run_plugins(
    db: Session, task: SyncTask, spec: SyncSpec, execution: SyncExecution, stats: dict[str, Any], log: ExecutionLog,
) -> None:
    copied_files = int(stats.get("copied_files") or 0)
    if int(stats.get("failed_files") or 0):
        log.line("跳过插件执行: 本次同步存在失败文件")
        return
    if copied_files <= 0:
        log.set_stage("sync_plugin_run")
        log.section("插件执行")
        log.line("跳过: 本次无新增同步文件")
        return
    try:
        sync_sync_plugin_definitions(db)
        plugins = SyncPluginRegistry(db).load_active_plugins()
        if not plugins:
            return
        sync_task_data = _task_data(task, spec, execution, stats)
        sync_tree = _sync_tree(db, sync_task_data, execution)

        log.set_stage("sync_plugin_task_before")
        log.section("插件前置")
        updated_list = PluginHookRunner.task_before(plugins, [sync_task_data], None, emit_line=log.line)
        sync_task_data = updated_list[0] if updated_list else sync_task_data

        log.set_stage("sync_plugin_run")
        log.section("插件执行")
        sync_task_data = PluginHookRunner.run(plugins, sync_task_data, None, sync_tree, emit_line=log.line)

        log.set_stage("sync_plugin_task_after")
        log.section("插件收尾")
        PluginHookRunner.task_after(plugins, [sync_task_data], None, emit_line=log.line)
    except Exception as e:
        log.set_stage("sync_plugin_error")
        log.section("插件异常")
        log.line(str(e).strip() or type(e).__name__)
