"""Xunlei personal files, folder paths and mutations."""

import logging
from typing import Dict, List, Optional

from .account import XunleiAccount
from .client import API_BASE, FILE_LIST_FILTERS

logger = logging.getLogger(__package__)


class XunleiFiles(XunleiAccount):
    def ls_dir(self, pdir_fid: str, max_items: int = 0, **kwargs) -> Dict:
        """列出用户网盘目录内容"""
        if not self._ensure_tokens_valid():
            return {"code": 1, "message": "Token 无效", "data": {"list": []}}

        try:
            file_list = []
            page_token = ""

            # 判断是否是根目录
            is_root = not pdir_fid or str(pdir_fid) == "0" or str(pdir_fid) == ""

            while True:
                params = {
                    "filters": FILE_LIST_FILTERS,
                    "with_audit": "true",
                    "thumbnail_size": "SIZE_SMALL",
                    "limit": 100,
                }

                # 只有访问子目录时才传递 parent_id 参数
                # 根目录时不传递 parent_id 参数
                if not is_root:
                    params["parent_id"] = str(pdir_fid)

                if page_token:
                    params["page_token"] = page_token

                result = self._request("GET", f"{API_BASE}/drive/v1/files", params=params)

                if self._has_error(result):
                    msg = self._get_error_message(result)
                    return {"code": 1, "message": msg, "data": {"list": []}}

                files = result.get("files", [])
                for item in files:
                    file_list.append(self._convert_xunlei_item(item))

                # max_items 限量：达到上限后提前终止分页
                if max_items > 0 and len(file_list) >= max_items:
                    file_list = file_list[:max_items]
                    break

                page_token = result.get("next_page_token", "")
                if not page_token:
                    break

            return {
                "code": 0,
                "message": "success",
                "data": {"list": file_list},
                "metadata": {"_total": len(file_list)},
            }

        except Exception as e:
            logger.error(f"[Xunlei] 列出目录失败: {e}")
            return {"code": 1, "message": str(e), "data": {"list": []}}

    def mkdir(self, dir_path: str) -> Dict:
        """创建目录"""
        if not self._ensure_tokens_valid():
            return {"code": 1, "message": "Token 无效"}

        try:
            parts = [p for p in dir_path.strip("/").split("/") if p]
            if not parts:
                return {"code": 1, "message": "目录路径无效"}

            parent_id = ""
            created_id = None
            created_name = None

            for name in parts:
                # 检查目录是否存在
                existing = self._find_by_name(parent_id, name, "drive#folder")
                if existing:
                    parent_id = existing.get("id", "")
                    created_id = parent_id
                    created_name = name
                    continue

                # 创建目录
                body = {
                    "kind": "drive#folder",
                    "parent_id": parent_id,
                    "name": name,
                }

                result = self._request("POST", f"{API_BASE}/drive/v1/files", body=body)

                if self._has_error(result):
                    msg = self._get_error_message(result)
                    return {"code": 1, "message": msg}

                parent_id = result.get("file", {}).get("id", "") or result.get("id", "")
                created_id = parent_id
                created_name = name

            return {
                "code": 0,
                "message": "success",
                "data": {"fid": created_id, "file_name": created_name},
            }
        except Exception as e:
            logger.error(f"[Xunlei] 创建目录失败: {e}")
            return {"code": 1, "message": str(e)}

    def _find_by_name(self, parent_id: str, name: str, kind: str = None) -> Optional[Dict]:
        """在指定目录下按名称查找文件/文件夹"""
        try:
            params = {
                "parent_id": parent_id,
                "filters": FILE_LIST_FILTERS,
                "limit": 100,
            }
            result = self._request("GET", f"{API_BASE}/drive/v1/files", params=params)

            for item in result.get("files", []):
                if item.get("name") == name:
                    if kind is None or item.get("kind") == kind:
                        return item
            return None
        except Exception:
            return None

    def rename(self, fid: str, file_name: str) -> Dict:
        """重命名文件"""
        if not self._ensure_tokens_valid():
            return {"code": 1, "message": "Token 无效"}

        try:
            body = {"name": file_name}
            result = self._request("PATCH", f"{API_BASE}/drive/v1/files/{fid}", body=body)

            if self._has_error(result):
                msg = self._get_error_message(result)
                return {"code": 1, "message": msg}

            return {"code": 0, "message": "success"}
        except Exception as e:
            logger.error(f"[Xunlei] 重命名失败: {e}")
            return {"code": 1, "message": str(e)}

    def delete(self, filelist: List[str]) -> Dict:
        """删除文件"""
        if not self._ensure_tokens_valid():
            return {"code": 1, "message": "Token 无效"}

        try:
            body = {"ids": filelist, "space": ""}
            result = self._request("POST", f"{API_BASE}/drive/v1/files:batchDelete", body=body)

            if self._has_error(result):
                msg = self._get_error_message(result)
                return {"code": 1, "message": msg}

            return {"code": 0, "message": "success"}
        except Exception as e:
            logger.error(f"[Xunlei] 删除失败: {e}")
            return {"code": 1, "message": str(e)}

    def get_fids(self, file_paths: List[str]) -> List[Dict]:
        """根据路径获取文件 ID"""
        if not self._ensure_tokens_valid():
            return []

        results = []

        for path in file_paths:
            if not path or path == "/":
                results.append({"file_path": "/", "fid": ""})
                continue

            parts = [p for p in path.strip("/").split("/") if p]
            parent_id = ""
            found = True

            for name in parts:
                item = self._find_by_name(parent_id, name)
                if item:
                    parent_id = item.get("id", "")
                else:
                    found = False
                    break

            if found:
                results.append({"file_path": path, "fid": parent_id})

        return results
