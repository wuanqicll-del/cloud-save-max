"""Guangya personal drive listings and folder operations."""
from __future__ import annotations

import re
from typing import Any, Dict, List

from .account import GuangyaAccount
from .responses import _extract_message, _extract_items, _clean_text, _is_success


class GuangyaFiles(GuangyaAccount):
    def _list_fs_items(self, parent_id: str | None, *, max_items: int = 0) -> list[dict[str, Any]]:
        items: list[dict[str, Any]] = []
        page = 0
        page_size = 50
        while True:
            payload = self._client.fs_files(parent_id=parent_id, page=page, page_size=page_size)
            if not _is_success(payload):
                raise RuntimeError(_extract_message(payload, "获取目录列表失败"))
            batch = _extract_items(payload)
            if not batch:
                break
            items.extend(batch)
            if max_items > 0 and len(items) >= max_items:
                return items[:max_items]
            if len(batch) < page_size:
                break
            page += 1
            if page > 200:
                break
        return items

    def ls_dir(self, pdir_fid: str, max_items: int = 0, **kwargs) -> Dict:
        try:
            self._ensure_login()
            raw_items = self._list_fs_items(self._normalize_root_parent_id(pdir_fid), max_items=max_items)
            items = [
                {
                    "fid": self._pick_item_id(item),
                    "file_name": self._pick_name(item),
                    "dir": self._pick_is_dir(item),
                    "size": self._pick_size(item),
                    "updated_at": self._pick_updated_at(item),
                    "share_fid_token": "",
                }
                for item in raw_items
            ]
            return {"code": 0, "message": "success", "data": {"list": items}}
        except Exception as exc:
            return {"code": 1, "message": str(exc), "data": {"list": []}}

    def _find_child_folder(self, parent_id: str | None, folder_name: str) -> dict[str, Any] | None:
        for item in self._list_fs_items(parent_id):
            if not self._pick_is_dir(item):
                continue
            if self._pick_name(item) == folder_name:
                return item
        return None

    def mkdir(self, dir_path: str) -> Dict:
        if not _clean_text(dir_path):
            return {"code": 1, "message": "目录不能为空", "data": {}}
        try:
            self._ensure_login()
            normalized = re.sub(r"/{2,}", "/", f"/{_clean_text(dir_path)}")
            if normalized == "/":
                return {"code": 0, "message": "success", "data": {"fid": "0"}}
            parts = [part for part in normalized.split("/") if part]
            parent_id: str | None = None
            for part in parts:
                existing = self._find_child_folder(parent_id, part)
                if existing is not None:
                    parent_id = self._pick_item_id(existing)
                    continue
                payload = self._client.fs_create_dir(part, parent_id=parent_id)
                self._raise_if_failed(payload, "创建目录失败")
                new_id = self._extract_task_id(payload)
                if not new_id:
                    existing = self._find_child_folder(parent_id, part)
                    if existing is None:
                        raise RuntimeError("创建目录后未找到目标目录")
                    new_id = self._pick_item_id(existing)
                parent_id = new_id
            return {"code": 0, "message": "success", "data": {"fid": self._normalize_output_fid(parent_id)}}
        except Exception as exc:
            return {"code": 1, "message": str(exc), "data": {}}

    def rename(self, fid: str, file_name: str) -> Dict:
        try:
            self._ensure_login()
            payload = self._client.fs_rename(_clean_text(fid), _clean_text(file_name))
            self._raise_if_failed(payload, "重命名失败")
            return {"code": 0, "message": "success", "data": {}}
        except Exception as exc:
            return {"code": 1, "message": str(exc), "data": {}}

    def delete(self, filelist: List[str]) -> Dict:
        try:
            self._ensure_login()
            if not filelist:
                return {"code": 0, "message": "success", "data": {}}
            payload = self._client.fs_delete([_clean_text(fid) for fid in filelist if _clean_text(fid)])
            self._raise_if_failed(payload, "删除失败")
            return {"code": 0, "message": "success", "data": {}}
        except Exception as exc:
            return {"code": 1, "message": str(exc), "data": {}}

    def get_fids(self, file_paths: List[str]) -> List[Dict]:
        try:
            self._ensure_login()
        except Exception:
            return []
        results: list[dict[str, str]] = []
        for path in file_paths:
            normalized = re.sub(r"/{2,}", "/", f"/{_clean_text(path)}")
            if normalized == "/":
                results.append({"file_path": "/", "fid": "0"})
                continue
            parent_id: str | None = None
            ok = True
            for part in [item for item in normalized.split("/") if item]:
                child = self._find_child_folder(parent_id, part)
                if child is None:
                    ok = False
                    break
                parent_id = self._pick_item_id(child)
            if ok and parent_id:
                results.append({"file_path": normalized, "fid": parent_id})
        return results
