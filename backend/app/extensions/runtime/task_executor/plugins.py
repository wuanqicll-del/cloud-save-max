from __future__ import annotations

import json
import logging
from typing import Any

from app.db.session import SessionLocal
from app.extensions.runtime.plugin_hooks import PluginHookRunner
from app.extensions.runtime.plugin_loader import sync_plugin_definitions
from app.extensions.runtime.plugin_registry import PluginRegistry


logger = logging.getLogger(__name__)


def refresh_plugins(db):
    try:
        with SessionLocal() as pdb:
            sync_plugin_definitions(pdb)
            pdb.commit()
    except Exception:
        pass
    try:
        db.expire_all()
    except Exception:
        pass


def before_task(db, log, task_data, default_adapter):
    registry = PluginRegistry(db)
    log.set_stage("load_plugins")
    plugins = registry.load_active_plugins()
    if not plugins:
        log.line("启用插件: (无)")
    log.set_stage("plugin_task_before")
    task_list = PluginHookRunner.task_before(plugins, [task_data], default_adapter, emit_line=log.line)
    return plugins, task_list[0] if task_list else task_data


def _describe(plugins, log, hook, *, drama):
    for item in plugins:
        instance = item.get("instance")
        key = getattr(item.get("definition"), "plugin_key", None) or ""
        if not getattr(instance, "is_active", False):
            if drama:
                log.line(f"SKIP: {key}（is_active=false）")
        elif not hasattr(instance, hook):
            log.line(f"SKIP: {key}（缺少 run）" if hook == "run" else f"INFO: {key}（无 task_after）")
        else:
            log.line(f"RUN: {key}" if hook == "run" else f"RUN: {key}（task_after）")


def finish_task(db, log, plugins, task_data, adapter, default_adapter, tree, *, has_new_files, batch):
    drama = str(task_data.get("task_type") or "") == "drama"
    if drama and not has_new_files:
        log.set_stage("plugin_run")
        log.section("插件执行")
        log.line("跳过: 本次无新增文件")
        return task_data
    if drama:
        registry = PluginRegistry(db)
        log.set_stage("load_plugins")
        loaded = registry.load_active_plugins()
        if batch:
            loaded = [p for p in loaded if p['definition'].plugin_key != 'auto_unarchive']
        # Keep the loaded plugin snapshot even if an execution hook raises.
        plugins.extend(loaded)
    log.set_stage("plugin_run")
    log.section("插件执行")
    if not plugins:
        log.line("无可执行插件")
    _describe(plugins, log, "run", drama=drama)
    task_data = PluginHookRunner.run(plugins, task_data, adapter, tree, emit_line=log.line)
    log.set_stage("plugin_task_after")
    log.section("插件收尾")
    log.line("说明: task_after 为可选钩子，缺少 task_after 不影响插件在“插件执行(run)”阶段运行。")
    _describe(plugins, log, "task_after", drama=drama)
    PluginHookRunner.task_after(plugins, [task_data], default_adapter or adapter, emit_line=log.line)
    return task_data


def run_drama_plugins(plugin_candidates):
    if not plugin_candidates:
        return
    try:
        with SessionLocal() as pdb:
            try:
                sync_plugin_definitions(pdb)
                pdb.commit()
            except Exception:
                pdb.rollback()
                logger.exception("追剧调度后置插件: 插件定义同步失败")
            try:
                plugins = PluginRegistry(pdb).load_active_plugins()
                pdb.rollback()
            except Exception:
                plugins = []
                logger.exception("追剧调度后置插件: 加载插件失败")
    except Exception:
        plugins = []
        logger.exception("追剧调度后置插件: 创建插件注册表失败")
    if not plugins:
        logger.warning("追剧调度后置插件: 无可用插件（可能尚未安装或全部禁用）")
        return
    deduped: dict[str, tuple[object, dict[str, Any], object, object]] = {}
    for item in plugins:
        plugin = item.get("instance")
        definition = item.get("definition")
        plugin_key = str(getattr(plugin, "plugin_name", "") or getattr(definition, "plugin_key", "") or "").strip()
        if not bool(getattr(plugin, "is_active", False)):
            continue
        if not hasattr(plugin, "run"):
            continue
        if not plugin_key:
            continue
        base_task_cfg = getattr(plugin, "default_task_config", None)
        if not isinstance(base_task_cfg, dict):
            base_task_cfg = {}
        for execution in plugin_candidates:
            if plugin_key == 'auto_unarchive' and getattr(execution, '_aggregate', False):
                continue
            task_data = getattr(execution, "_runtime_task_data", None)
            adapter = getattr(execution, "_runtime_adapter", None)
            tree = getattr(execution, "_runtime_tree", None)
            if not isinstance(task_data, dict) or adapter is None or tree is None:
                continue
            merged_cfg = dict(base_task_cfg)
            addition_cfg = (task_data.get("addition") or {}).get(plugin_key)
            if isinstance(addition_cfg, dict):
                merged_cfg.update(addition_cfg)
            cfg_key = json.dumps(merged_cfg, ensure_ascii=False, sort_keys=True)
            context_key = json.dumps(
                {
                    "taskname": str(task_data.get("taskname") or ""),
                    "savepath": str(task_data.get("savepath") or ""),
                    "task_type": str(task_data.get("task_type") or ""),
                },
                ensure_ascii=False,
                sort_keys=True,
            )
            account_key = f"{str(getattr(adapter, 'DRIVE_TYPE', '') or '')}:{str(getattr(adapter, 'account_name', '') or '')}"
            dedupe_key = f"{plugin_key}|{account_key}|{cfg_key}|{context_key}"
            if dedupe_key not in deduped:
                deduped[dedupe_key] = (plugin, task_data, adapter, tree)
    for plugin, task_data, adapter, tree in deduped.values():
        plugin_key = str(getattr(plugin, "plugin_name", "") or getattr(plugin, "__class__", type(plugin)).__name__ or "").strip()
        try:
            plugin.run(task_data, account=adapter, tree=tree)
        except Exception:
            logger.exception("追剧调度后置插件: 执行失败 plugin=%s", plugin_key)
