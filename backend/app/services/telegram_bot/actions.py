from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any

from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from app.services.drives.browse import drive_adapter, resolve_account, resolve_drive_directory
from app.extensions.runtime.adapter_registry import AdapterRegistry
from app.extensions.runtime.sync_executor import SyncExecutor
from app.models.sync_execution import SyncExecution
from app.models.sync_task import SyncTask
from app.models.task import Task
from app.models.task_execution import TaskExecution
from app.schemas.task_browse import SharePreviewBatchIn, SharePreviewIn
from app.services.drama.dashboard import build_drama_overview
from app.services.drama.manual import manual_runs
from app.services.drives.accounts import build_capacity_overview
from app.services.magic_regex import list_enabled_effective_rules_for_picker
from app.services.media_discovery import tmdb_search
from app.services.openlist.browse import browse_openlist
from app.services.openlist.settings import get_openlist_client
from app.services.resource_search import fetch_task_suggestions
from app.services.shares.batch import preview_share_batch
from app.services.shares.preview import preview_share
from app.services.sync.control import request_sync_cancel
from app.services.sync.paths import browse_local_dir
from app.services.sync.queries import list_sync_executions, sync_task_detail, sync_task_page
from app.services.sync.tasks import (
    create_sync_task,
    delete_sync_task,
    get_sync_task,
    update_sync_task,
)
from app.services.drama.tasks import create_task, delete_task, get_task, set_task_enabled, update_task
from app.services.telegram_bot import browsers, search, shares, summaries
from app.services.telegram_bot.accounts import AccountActions
from app.services.telegram_bot.session_store import load_json_object
from app.services.telegram_bot.settings import SettingsActions


@dataclass
class TelegramBotActions(AccountActions, SettingsActions):
    db: Session

    def build_status_summary(self) -> dict[str, Any]:
        drama = build_drama_overview(self.db, days=30)
        capacity = build_capacity_overview(self.db)
        sync_total = self.db.execute(select(func.count(SyncTask.id))).scalar_one()
        sync_running = (
            self.db.execute(select(func.count(SyncExecution.id)).where(SyncExecution.status == "running", SyncExecution.finished_at.is_(None)))
            .scalar_one()
        )
        task_total, task_enabled = self.db.execute(
            select(func.count(Task.id), func.count(case((Task.enabled.is_(True), Task.id))))
        ).one()
        return {
            "tasks_total": int(task_total or 0),
            "tasks_enabled": int(task_enabled or 0),
            "sync_total": int(sync_total or 0),
            "sync_running": int(sync_running or 0),
            "drama_summary": drama.get("summary") or {},
            "capacity_summary": (capacity.get("summary") or {}),
            "updated_at": summaries.dump_dt(datetime.now()),
        }

    def list_tasks(self, *, page: int = 1, page_size: int = 8, task_type: str | None = None) -> dict[str, Any]:
        page = max(1, int(page or 1))
        query = select(Task.id, Task.taskname, Task.enabled, Task.account_name, Task.savepath)
        if task_type:
            query = query.where(Task.task_type == task_type)
        total = self.db.scalar(select(func.count()).select_from(query.subquery()))
        start = (page - 1) * page_size
        rows = self.db.execute(query.order_by(Task.id.desc()).offset(start).limit(page_size)).mappings()
        return {"items": [dict(row) for row in rows], "total": total, "page": page, "page_size": page_size}

    def get_task_detail(self, task_id: int) -> dict[str, Any]:
        return summaries.task_to_dict(self.db, get_task(self.db, int(task_id)))

    def toggle_task(self, task_id: int) -> dict[str, Any]:
        task = get_task(self.db, int(task_id))
        task = set_task_enabled(self.db, int(task.id), not bool(task.enabled))
        self.db.commit()
        self.db.refresh(task)
        return summaries.task_to_dict(self.db, task)

    def delete_task(self, task_id: int) -> None:
        delete_task(self.db, int(task_id), can_write_sync=True)
        self.db.commit()

    def save_task(self, *, task_id: int | None = None, payload: dict[str, Any]) -> dict[str, Any]:
        data = dict(payload or {})
        if task_id is None:
            task = create_task(self.db, **data)
        else:
            task = update_task(self.db, int(task_id), **data)
        self.db.commit()
        self.db.refresh(task)
        return summaries.task_to_dict(self.db, task)

    def run_task(self, task_id: int) -> dict[str, Any]:
        task = get_task(self.db, int(task_id))
        execution = manual_runs(self.db, task, source='telegram.tasks.run')
        return summaries.task_execution_summary(execution) or {}

    def list_task_executions(self, task_id: int, *, limit: int = 5) -> list[dict[str, Any]]:
        rows = self.db.execute(select(TaskExecution.id, TaskExecution.status, TaskExecution.stage, TaskExecution.message,
                                      TaskExecution.started_at, TaskExecution.finished_at)
                               .where(TaskExecution.task_id == int(task_id)).order_by(TaskExecution.id.desc()).limit(int(limit)))
        return [summaries.task_execution_summary(x) or {} for x in rows]

    def replace_task_shareurl(
        self,
        task_id: int,
        shareurl: str,
        *,
        account_name: str | None = None,
        tmdb_id: int | None = None,
        tmdb_media_type: str | None = None,
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {"shareurl": shareurl}
        if account_name is not None:
            payload["account_name"] = account_name
        if tmdb_id:
            payload["tmdb_id"] = int(tmdb_id)
        if tmdb_media_type:
            payload["tmdb_media_type"] = str(tmdb_media_type)
        task = update_task(self.db, int(task_id), **payload)
        self.db.commit()
        self.db.refresh(task)
        return summaries.task_to_dict(self.db, task)

    def list_sync_tasks(self, *, page: int = 1, page_size: int = 8) -> dict[str, Any]:
        page = max(1, int(page or 1))
        views, total = sync_task_page(self.db, page=page, page_size=page_size)
        return {"items": [summaries.sync_task_to_dict(view) for view in views], "total": total, "page": page, "page_size": page_size}

    def list_sync_task_options(self) -> list[dict[str, Any]]:
        items = self.db.execute(select(SyncTask.id, SyncTask.uid, SyncTask.name, SyncTask.enabled, SyncTask.mode)
                                .order_by(SyncTask.id.desc()))
        return [
            {
                "id": int(item.id),
                "uid": str(item.uid or ""),
                "name": str(item.name or ""),
                "enabled": bool(item.enabled),
                "mode": str(item.mode or ""),
            }
            for item in items
        ]

    def list_drama_task_options(self) -> list[dict[str, Any]]:
        rows = self.db.execute(select(Task.id, Task.task_uid, Task.taskname, Task.enabled)
                               .where(Task.task_type == 'drama').order_by(Task.id.desc())).mappings()
        return [dict(row) for row in rows]

    def get_sync_task_detail(self, sync_task_id: int) -> dict[str, Any]:
        task = get_sync_task(self.db, int(sync_task_id))
        return summaries.sync_task_to_dict(sync_task_detail(self.db, task))

    def toggle_sync_task(self, sync_task_id: int) -> dict[str, Any]:
        task = get_sync_task(self.db, int(sync_task_id))
        task = update_sync_task(self.db, int(task.id), enabled=(not bool(task.enabled)))
        self.db.commit()
        self.db.refresh(task)
        return summaries.sync_task_to_dict(sync_task_detail(self.db, task))

    def delete_sync_task(self, sync_task_id: int) -> None:
        delete_sync_task(self.db, int(sync_task_id))
        self.db.commit()

    def save_sync_task(self, *, sync_task_id: int | None = None, payload: dict[str, Any]) -> dict[str, Any]:
        data = dict(payload or {})
        if sync_task_id is None:
            task = create_sync_task(self.db, **data)
        else:
            if data.get('strategy') is not None:
                # The bot editor exposes only a subset of the strategy fields.
                saved = get_sync_task(self.db, int(sync_task_id))
                data['strategy'] = {**load_json_object(saved.strategy_json), **data['strategy']}
            task = update_sync_task(self.db, int(sync_task_id), **data)
        self.db.commit()
        self.db.refresh(task)
        return summaries.sync_task_to_dict(sync_task_detail(self.db, task))

    def run_sync_task(self, sync_task_id: int) -> dict[str, Any]:
        task = get_sync_task(self.db, int(sync_task_id))
        execution = SyncExecutor(self.db).run_sync_task(task)
        self.db.commit()
        self.db.refresh(execution)
        return summaries.sync_execution_summary(execution) or {}

    def cancel_sync_task(self, sync_task_id: int, execution_id: int) -> dict[str, Any] | None:
        execution, changed = request_sync_cancel(
            self.db, int(sync_task_id), execution_id=execution_id, status_message="cancel requested from tg"
        )
        if changed:
            self.db.commit()
            self.db.refresh(execution)
        return summaries.sync_execution_summary(execution)

    def list_sync_executions(self, sync_task_id: int, *, limit: int = 5) -> list[dict[str, Any]]:
        rows = list_sync_executions(self.db, int(sync_task_id), limit=int(limit))
        return [summaries.sync_execution_summary(x) or {} for x in rows]

    def list_magic_regex_rules(self) -> list[dict[str, str]]:
        return [dict(item) for item in list_enabled_effective_rules_for_picker(self.db)]

    def search_resources(self, keyword: str, *, drive_type: str | None = None) -> dict[str, Any]:
        items, changed, message = fetch_task_suggestions(self.db, keyword=keyword, deep=0, drive_type=drive_type)
        verified_items: list[dict[str, Any]] = [dict(x) for x in items]
        shareurls = [url for x in items if (url := str(x.get("shareurl") or "").strip())]
        if shareurls:
            message, preview_changed = search.verify_resources(self.db, verified_items, shareurls, message)
            changed = changed or preview_changed
        if changed:
            self.db.commit()
        return {"items": verified_items, "message": message}

    def search_tmdb_media(self, keyword: str, *, media_type: str = "multi", year: str | None = None) -> dict[str, Any]:
        configured, items, page_no, total_pages, total_results = tmdb_search(
            self.db, q=keyword, search_type=media_type, page=1, year=year
        )
        rows = [search.tmdb_result(self.db, item, configured) for item in items]
        self.db.commit()
        return {
            "configured": configured,
            "items": rows,
            "page": page_no,
            "total_pages": total_pages,
            "total_results": total_results,
        }

    def extract_share_candidates(self, text: str) -> list[dict[str, Any]]:
        raw_text = str(text or "").strip()
        if not raw_text:
            return []
        urls = shares.all_http_urls(raw_text)
        candidates: list[dict[str, Any]] = []
        for url in urls:
            drive_type = AdapterRegistry.detect_drive_type(url)
            if drive_type is None:
                continue
            candidates.append({"shareurl": url, "drive_type": drive_type})
        if candidates:
            return candidates
        drive_type = AdapterRegistry.detect_drive_type(raw_text)
        if drive_type is None:
            return []
        extracted_url = urls[0] if urls else raw_text
        return [{"shareurl": extracted_url, "drive_type": drive_type}]

    def inspect_share_candidate(self, text: str, shareurl: str) -> dict[str, Any] | None:
        raw_text = str(text or "").strip()
        picked_shareurl = str(shareurl or "").strip()
        if not raw_text or not picked_shareurl:
            return None
        drive_type = AdapterRegistry.detect_drive_type(picked_shareurl) or AdapterRegistry.detect_drive_type(raw_text)
        if drive_type is None:
            return None
        pwd_id, passcode, extracted_pdir_fid = shares.parse_candidate(raw_text, drive_type)
        if not pwd_id:
            return {
                "raw_text": raw_text,
                "shareurl": picked_shareurl,
                "drive_type": drive_type,
                "parsed": False,
                "preview_ok": False,
                "preview_message": "无法解析分享链接",
                "matched_task": None,
                "suggested_account_name": None,
                "resolved_pdir_fid": None,
                "latest_video": None,
            }

        preview_changed = False
        try:
            preview_out, preview_changed = preview_share_batch(self.db, SharePreviewBatchIn(shareurls=[raw_text], account_name=None))
            preview_item = (preview_out.items or [None])[0]
        except Exception as exc:
            preview_item = {"ok": False, "message": str(exc)}
        if preview_changed:
            self.db.commit()

        candidate_urls = list(dict.fromkeys([raw_text, picked_shareurl]))
        task = (
            self.db.execute(select(Task).where(Task.shareurl.in_(candidate_urls)).order_by(Task.id.asc()))
            .scalars()
            .first()
        )
        latest_raw = getattr(preview_item, "latest_video", None)
        latest_video = latest_raw.model_dump(mode="json") if latest_raw is not None else None
        return {
            "raw_text": raw_text,
            "shareurl": picked_shareurl,
            "resolved_shareurl": picked_shareurl,
            "drive_type": drive_type,
            "parsed": True,
            "pwd_id": pwd_id,
            "passcode": passcode,
            "preview_ok": bool(getattr(preview_item, "ok", False)),
            "preview_message": getattr(preview_item, "message", None),
            "suggested_account_name": getattr(preview_item, "suggested_account_name", None),
            "resolved_pdir_fid": str(extracted_pdir_fid or "") or None,
            "latest_video": latest_video,
            "matched_task": summaries.task_to_dict(self.db, task) if task is not None else None,
        }

    def preview_task_share(
        self,
        *,
        shareurl: str,
        account_name: str | None = None,
        pdir_fid: str | None = None,
        max_items: int = 200,
        taskname: str | None = None,
        pattern: str | None = None,
        replace: str | None = None,
        savepath: str | None = None,
        ignore_extension: bool | None = None,
        tmdb_id: int | None = None,
        tmdb_media_type: str | None = None,
        addition: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        options = addition or {}
        keys = ('min_size', 'filter_words', 'file_filter', 'file_filter_mode',
                'file_min_date', 'filename_min_date', 'dir_min_date', 'folder_filter', 'folder_exclude',
                'folder_filter_mode', 'folder_exclude_mode', 'folder_priority', 'folder_priority_mode', 'rename_mode')
        payload = SharePreviewIn(
            **{key: options[key] for key in keys if options.get(key) is not None},
            shareurl=str(shareurl or "").strip(),
            account_name=str(account_name or "").strip() or None,
            pdir_fid=str(pdir_fid or "").strip() or None,
            max_items=int(max_items or 200),
            taskname=str(taskname or "").strip() or None,
            pattern=str(pattern or "").strip() or None,
            replace=str(replace or "").strip() or None,
            savepath=str(savepath or "").strip() or None,
            ignore_extension=ignore_extension,
            tmdb_id=tmdb_id,
            tmdb_media_type=str(tmdb_media_type or "").strip() or None,
        )
        out = preview_share(payload, db=self.db)
        return shares.format_task_preview(payload, out.model_dump(mode="json"))

    def browse_task_drive(
        self,
        *,
        dir_path: str,
        account_name: str | None = None,
        shareurl: str | None = None,
        max_items: int = 100,
    ) -> dict[str, Any]:
        chosen_account, drive_type = resolve_account(self.db, str(account_name or '').strip() or None, shareurl)
        adapter = drive_adapter(self.db, chosen_account, shareurl)

        raw_dir_path = str(dir_path or "").strip() or "/"
        pdir_fid, paths = resolve_drive_directory(adapter, raw_dir_path, empty_path='/')
        items = browsers.drive_items(adapter, str(pdir_fid), max_items) if pdir_fid else []
        return {
            "account_name": chosen_account,
            "drive_type": drive_type,
            "dir_path": raw_dir_path,
            "exists": bool(pdir_fid),
            "pdir_fid": str(pdir_fid) if pdir_fid else None,
            "items": items,
            "paths": paths,
        }

    def browse_sync_path(self, *, path_type: str, dir_path: str, max_items: int = 100) -> dict[str, Any]:
        path_type = str(path_type or "").strip().lower()
        if path_type == "local":
            rel, exists, items, paths = browse_local_dir(dir_path)
            items.sort(key=lambda x: (not bool(x.get("is_dir")), str(x.get("name") or "").lower()))
            return {"path_type": path_type, "dir_path": rel, "exists": exists, "items": items[: int(max_items)], "paths": paths}
        if path_type == "openlist":
            result = browse_openlist(
                get_openlist_client(self.db), dir_path, max_items=max_items, refresh=False, profile="telegram"
            )
            return {"path_type": path_type, **result}
        raise ValueError("不支持的路径类型")
