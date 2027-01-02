"""Aliyun share access, item conversion and shared folder paths."""

import re
import logging
from typing import Dict, List, Tuple, Optional, Any

from .client import (
    ADRIVE_V2_SHARE_LINK_GET_SHARE_BY_ANONYMOUS,
    V2_SHARE_LINK_GET_SHARE_TOKEN,
    ADRIVE_V2_FILE_LIST_BY_SHARE,
    ADRIVE_V2_FILE_GET_BY_SHARE,
    ADRIVE_V1_FILE_GET_PATH,
    AliyunClient,
)

logger = logging.getLogger(__package__)


class AliyunShares(AliyunClient):
    def extract_url(self, url: str) -> Tuple[Optional[str], str, Any, List]:
        """解析阿里云盘分享链接"""
        pwd_id = None
        passcode = ""
        pdir_fid = "root"
        paths = []

        # 格式: https://www.alipan.com/s/xxxxx 或 https://www.aliyundrive.com/s/xxxxx
        match_s = re.search(r"/s/([a-zA-Z0-9]+)", url)
        if match_s:
            pwd_id = match_s.group(1)

        # 提取提取码
        match_pwd = re.search(r"(?:pwd|password|提取码)[=:：]?\s*([a-zA-Z0-9]{4})", url)
        if match_pwd:
            passcode = match_pwd.group(1)

        # 提取子目录 ID
        if "#/list/share/" in url:
            raw_fid = url.split("#/list/share/")[-1]
            match_fid = re.match(r"(\w+)", raw_fid)
            if match_fid:
                pdir_fid = match_fid.group(1)

        return pwd_id, passcode, pdir_fid, paths

    def get_stoken(self, pwd_id: str, passcode: str = "") -> Dict:
        """获取分享令牌"""
        try:
            # 先获取分享信息
            share_info = self._get_share_info(pwd_id)
            if not share_info or share_info.get("code"):
                code = share_info.get("code", "Unknown") if share_info else "Unknown"
                return {
                    "status": 400,
                    "code": 1,
                    "message": self._get_error_message(code),
                }

            # 获取 share_token
            share_token = self._get_share_token(pwd_id, passcode)
            if not share_token or share_token.get("code"):
                code = share_token.get("code", "Unknown") if share_token else "Unknown"
                return {
                    "status": 400,
                    "code": 1,
                    "message": self._get_error_message(code),
                }

            return {
                "status": 200,
                "code": 0,
                "data": {
                    "stoken": share_token.get("share_token", ""),
                    "share_id": pwd_id,
                    "share_info": share_info,
                },
                "message": "success",
            }
        except Exception as e:
            logger.error(f"[Aliyun] 获取分享令牌失败: {e}")
            return {"status": 500, "code": 1, "message": str(e)}

    def _get_share_info(self, share_id: str) -> Dict:
        """获取分享信息（匿名）"""
        body = {"share_id": share_id}
        resp = self._request("POST", ADRIVE_V2_SHARE_LINK_GET_SHARE_BY_ANONYMOUS, body=body, ignore_auth=True)
        return self._check_response(resp)

    def _get_share_token(self, share_id: str, share_pwd: str = "") -> Dict:
        """获取分享 token"""
        body = {"share_id": share_id, "share_pwd": share_pwd}
        resp = self._request("POST", V2_SHARE_LINK_GET_SHARE_TOKEN, body=body, ignore_auth=True)
        return self._check_response(resp)

    def get_detail(
        self,
        pwd_id: str,
        stoken: str,
        pdir_fid: str,
        _fetch_share: int = 0,
        fetch_share_full_path: int = 0,
    ) -> Dict:
        """获取分享文件详情列表"""
        try:
            parent_file_id = pdir_fid if pdir_fid and pdir_fid != "0" else "root"

            # 获取文件列表
            file_list = []
            marker = ""
            while True:
                body = {
                    "share_id": pwd_id,
                    "parent_file_id": parent_file_id,
                    "limit": 100,
                    "marker": marker,
                    "order_by": "name",
                    "order_direction": "ASC",
                }
                headers = {"x-share-token": stoken}

                resp = self._request("POST", ADRIVE_V2_FILE_LIST_BY_SHARE, body=body, headers=headers, ignore_auth=True)
                data = self._check_response(resp)

                if data.get("code"):
                    return {
                        "code": 1,
                        "message": self._get_error_message(data.get("code")),
                        "data": {"list": []},
                    }

                items = data.get("items", [])
                for item in items:
                    file_info = self._convert_share_item(item)
                    file_list.append(file_info)

                marker = data.get("next_marker", "")
                if not marker:
                    break

            # 获取面包屑路径
            full_path = []
            if fetch_share_full_path and parent_file_id != "root":
                full_path = self._get_share_path(pwd_id, stoken, parent_file_id)

            return {
                "code": 0,
                "message": "success",
                "data": {"list": file_list, "full_path": full_path},
                "metadata": {"_total": len(file_list)},
            }
        except Exception as e:
            logger.error(f"[Aliyun] 获取分享详情失败: {e}")
            return {"code": 1, "message": str(e), "data": {"list": []}}

    def _get_share_path(self, share_id: str, share_token: str, file_id: str) -> List[Dict]:
        """获取分享文件的路径（面包屑）"""
        if not file_id or file_id == "root":
            return []

        try:
            # 方法1: 先获取文件信息得到 drive_id，再调用 get_path API
            file_info = self._get_share_file_info(share_id, share_token, file_id)
            if file_info and file_info.get("drive_id"):
                drive_id = file_info.get("drive_id")
                body = {"drive_id": drive_id, "file_id": file_id}
                headers = {"x-share-token": share_token}

                resp = self._request("POST", ADRIVE_V1_FILE_GET_PATH, body=body, headers=headers, ignore_auth=True)
                data = self._check_response(resp)

                if not data.get("code"):
                    items = data.get("items", [])
                    path = []
                    for item in items:
                        if item.get("file_id") != "root":
                            path.append({
                                "fid": item.get("file_id", ""),
                                "file_name": item.get("name", ""),
                            })
                    return path

            # 方法2: 如果上述方法失败，使用 BFS 遍历
            return self._bfs_share_path(share_id, share_token, file_id)
        except Exception as e:
            return []

    def _get_share_file_info(self, share_id: str, share_token: str, file_id: str) -> Optional[Dict]:
        """获取分享文件的详细信息"""
        try:
            body = {"share_id": share_id, "file_id": file_id}
            headers = {"x-share-token": share_token}

            resp = self._request("POST", ADRIVE_V2_FILE_GET_BY_SHARE, body=body, headers=headers, ignore_auth=True)
            data = self._check_response(resp)

            if not data.get("code"):
                return data
            return None
        except Exception as e:
            return None

    def _bfs_share_path(self, share_id: str, share_token: str, target_file_id: str) -> List[Dict]:
        """通过 BFS 遍历获取分享文件的路径（备用方法）"""
        from collections import deque

        # 队列元素：(当前目录ID, 当前路径列表)
        queue = deque([("root", [])])
        visited = {"root"}

        while queue:
            current_id, current_path = queue.popleft()

            # 获取当前目录的文件列表
            body = {
                "share_id": share_id,
                "parent_file_id": current_id,
                "limit": 100,
                "order_by": "name",
                "order_direction": "ASC",
            }
            headers = {"x-share-token": share_token}

            try:
                resp = self._request("POST", ADRIVE_V2_FILE_LIST_BY_SHARE, body=body, headers=headers, ignore_auth=True)
                data = self._check_response(resp)

                if data.get("code"):
                    continue

                items = data.get("items", [])
                for item in items:
                    item_id = item.get("file_id", "")
                    item_name = item.get("name", "")
                    is_folder = item.get("type") == "folder"

                    # 找到目标文件
                    if item_id == target_file_id:
                        return current_path + [{"fid": item_id, "file_name": item_name}]

                    # 如果是文件夹且未访问过，加入队列继续搜索
                    if is_folder and item_id not in visited:
                        visited.add(item_id)
                        new_path = current_path + [{"fid": item_id, "file_name": item_name}]
                        queue.append((item_id, new_path))
            except Exception as e:
                continue

        return []

    def _convert_share_item(self, item: Dict) -> Dict:
        """转换阿里云盘分享文件项为统一格式"""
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
