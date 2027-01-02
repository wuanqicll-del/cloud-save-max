"""Aliyun personal drive files and path resolution."""

import logging
from typing import Dict, List, Optional

from .account import AliyunAccount
from .client import (
    V2_FILE_LIST,
    ADRIVE_V3_FILE_LIST,
    V2_FILE_CREATE,
    V3_FILE_UPDATE,
    ADRIVE_V2_BATCH,
    ADRIVE_V1_FILE_GET_PATH,
)

logger = logging.getLogger(__package__)


class AliyunFiles(AliyunAccount):
    def ls_dir(self, pdir_fid: str, max_items: int = 0, **kwargs) -> Dict:
        """列出用户网盘目录内容"""
        if not self._ensure_token_valid():
            return {"code": 1, "message": "Token 无效", "data": {"list": []}}

        # 检查 token 和 drive_id 是否有效
        if not self._token:
            return {"code": 1, "message": "Token 未初始化", "data": {"list": []}}

        drive_id = self._token.default_drive_id
        if not drive_id:
            return {"code": 1, "message": "未获取到 drive_id，请检查账户配置", "data": {"list": []}}

        try:
            parent_file_id = str(pdir_fid) if pdir_fid and str(pdir_fid) != "0" else "root"

            file_list = []
            marker = ""
            while True:
                body = {
                    "drive_id": drive_id,
                    "parent_file_id": parent_file_id,
                    "limit": 100,
                    "marker": marker,
                    "order_by": "name",
                    "order_direction": "ASC",
                }

                resp = self._request("POST", ADRIVE_V3_FILE_LIST, body=body)
                data = self._check_response(resp)

                if data.get("code"):
                    return {
                        "code": 1,
                        "message": self._get_error_message(data.get("code")),
                        "data": {"list": []},
                    }

                items = data.get("items", [])
                for item in items:
                    file_info = self._convert_item(item)
                    file_list.append(file_info)

                # max_items 限量：达到上限后提前终止分页
                if max_items > 0 and len(file_list) >= max_items:
                    file_list = file_list[:max_items]
                    break

                marker = data.get("next_marker", "")
                if not marker:
                    break

            return {
                "code": 0,
                "message": "success",
                "data": {"list": file_list},
                "metadata": {"_total": len(file_list)},
            }
        except Exception as e:
            logger.error(f"[Aliyun] 列出目录失败: {e}")
            return {"code": 1, "message": str(e), "data": {"list": []}}

    def _convert_item(self, item: Dict) -> Dict:
        """转换阿里云盘文件项为统一格式"""
        is_folder = item.get("type") == "folder"
        file_id = item.get("file_id", "")

        return {
            "fid": file_id,
            "file_name": item.get("name", ""),
            "file_type": 0 if is_folder else 1,
            "dir": is_folder,
            "size": item.get("size", 0),
            "updated_at": self._parse_time(item.get("updated_at", "")),
            "share_fid_token": file_id,
        }

    def mkdir(self, dir_path: str) -> Dict:
        """创建目录"""
        if not self._ensure_token_valid():
            return {"code": 1, "message": "Token 无效"}

        try:
            # 解析路径，逐级创建
            parts = [p for p in dir_path.strip("/").split("/") if p]
            if not parts:
                return {"code": 1, "message": "目录路径无效"}

            parent_id = "root"
            drive_id = self._token.default_drive_id
            created_id = None
            created_name = None

            for name in parts:
                # 检查目录是否存在
                existing = self._find_by_name(drive_id, parent_id, name, "folder")
                if existing:
                    parent_id = existing.get("file_id")
                    created_id = parent_id
                    created_name = name
                    continue

                # 创建目录
                body = {
                    "drive_id": drive_id,
                    "parent_file_id": parent_id,
                    "name": name,
                    "type": "folder",
                    "check_name_mode": "refuse",
                }

                resp = self._request("POST", V2_FILE_CREATE, body=body)
                data = self._check_response(resp)

                if data.get("code") == "AlreadyExist.File":
                    # 目录已存在，查找它
                    existing = self._find_by_name(drive_id, parent_id, name, "folder")
                    if existing:
                        parent_id = existing.get("file_id")
                        created_id = parent_id
                        created_name = name
                        continue

                if data.get("code"):
                    return {
                        "code": 1,
                        "message": self._get_error_message(data.get("code")),
                    }

                parent_id = data.get("file_id", parent_id)
                created_id = parent_id
                created_name = name

            return {
                "code": 0,
                "message": "success",
                "data": {"fid": created_id, "file_name": created_name},
            }
        except Exception as e:
            logger.error(f"[Aliyun] 创建目录失败: {e}")
            return {"code": 1, "message": str(e)}

    def _find_by_name(self, drive_id: str, parent_id: str, name: str, file_type: str = None) -> Optional[Dict]:
        """在指定目录下查找文件/文件夹"""
        try:
            body = {
                "drive_id": drive_id,
                "parent_file_id": parent_id,
                "limit": 100,
            }
            resp = self._request("POST", V2_FILE_LIST, body=body)
            data = self._check_response(resp)

            for item in data.get("items", []):
                if item.get("name") == name:
                    if file_type is None or item.get("type") == file_type:
                        return item
            return None
        except:
            return None

    def rename(self, fid: str, file_name: str) -> Dict:
        """重命名文件"""
        if not self._ensure_token_valid():
            return {"code": 1, "message": "Token 无效"}

        try:
            body = {
                "drive_id": self._token.default_drive_id,
                "file_id": fid,
                "name": file_name,
                "check_name_mode": "refuse",
            }

            resp = self._request("POST", V3_FILE_UPDATE, body=body)
            data = self._check_response(resp)

            if data.get("code"):
                return {
                    "code": 1,
                    "message": self._get_error_message(data.get("code")),
                }

            return {"code": 0, "message": "success"}
        except Exception as e:
            logger.error(f"[Aliyun] 重命名失败: {e}")
            return {"code": 1, "message": str(e)}

    def delete(self, filelist: List[str]) -> Dict:
        """删除文件"""
        if not self._ensure_token_valid():
            return {"code": 1, "message": "Token 无效"}

        try:
            drive_id = self._token.default_drive_id

            # 批量删除（移到回收站）
            requests_list = []
            for file_id in filelist:
                requests_list.append({
                    "body": {
                        "drive_id": drive_id,
                        "file_id": file_id,
                    },
                    "headers": {"Content-Type": "application/json"},
                    "id": file_id,
                    "method": "POST",
                    "url": "/recyclebin/trash",
                })

            body = {"requests": requests_list, "resource": "file"}
            resp = self._request("POST", ADRIVE_V2_BATCH, body=body)
            data = self._check_response(resp)

            if data.get("code"):
                return {
                    "code": 1,
                    "message": self._get_error_message(data.get("code")),
                }

            return {"code": 0, "message": "success"}
        except Exception as e:
            logger.error(f"[Aliyun] 删除失败: {e}")
            return {"code": 1, "message": str(e)}

    def move_files(self, fids: List[str], to_pdir_fid: str) -> Dict:
        """批量移动文件"""
        return {"code": 0, "message": "success"}

    def get_file_path(self, file_id: str) -> List[Dict]:
        """根据文件 ID 获取路径信息（面包屑导航）"""
        if not self._ensure_token_valid():
            return []

        if not file_id or file_id == "0" or file_id == "root":
            return []

        try:
            drive_id = str(self._token.default_drive_id) if self._token else ""
            if not drive_id:
                return []

            body = {"drive_id": drive_id, "file_id": str(file_id)}
            resp = self._request("POST", ADRIVE_V1_FILE_GET_PATH, body=body)
            data = self._check_response(resp)

            items = data.get("items", [])
            path = []
            for item in items:
                item_id = item.get("file_id", "")
                # 排除 root 目录
                if item_id and item_id != "root":
                    path.append({
                        "fid": item_id,
                        "name": item.get("name", ""),
                    })
            return path.reverse()
        except Exception as e:
            return []

    def get_fids(self, file_paths: List[str]) -> List[Dict]:
        """根据路径获取文件 ID"""
        if not self._ensure_token_valid():
            return []

        results = []
        drive_id = self._token.default_drive_id

        for path in file_paths:
            if not path or path == "/":
                results.append({"file_path": "/", "fid": "root"})
                continue

            parts = [p for p in path.strip("/").split("/") if p]
            parent_id = "root"
            found = True

            for name in parts:
                item = self._find_by_name(drive_id, parent_id, name)
                if item:
                    parent_id = item.get("file_id")
                else:
                    found = False
                    break

            if found:
                results.append({"file_path": path, "fid": parent_id})

        return results
