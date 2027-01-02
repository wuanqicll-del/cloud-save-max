"""Baidu share links, access checks and shared folder traversal."""

import re
import logging
from typing import Dict, List, Tuple, Optional, Any
from urllib.parse import unquote

from .client import BaiduClient

logger = logging.getLogger(__package__)


class BaiduShares(BaiduClient):
    def extract_url(self, url: str) -> Tuple[Optional[str], str, Any, List]:
        """解析百度网盘分享链接"""
        pwd_id = None
        passcode = ""
        pdir_fid = "/"
        paths = []

        # 格式1: /s/1xxxxx
        match_s = re.search(r"/s/([a-zA-Z0-9_-]+)", url)
        if match_s:
            pwd_id = match_s.group(1)
        else:
            # 格式2: surl=xxxxx
            match_surl = re.search(r"surl=([a-zA-Z0-9_-]+)", url)
            if match_surl:
                pwd_id = "1" + match_surl.group(1)

        # 提取提取码
        match_pwd = re.search(r"(?:pwd|password)=([a-zA-Z0-9]+)", url)
        if match_pwd:
            passcode = match_pwd.group(1)
        else:
            match_hash = re.search(r"#([a-zA-Z0-9]{4})\b", url)
            if match_hash:
                passcode = match_hash.group(1)

        # 提取子目录 ID
        if "#/list/share/" in url:
            raw_fid = url.split("#/list/share/")[-1]
            match_fid = re.match(r"(\w+)", raw_fid)
            if match_fid:
                pdir_fid = match_fid.group(1)

        return pwd_id, passcode, pdir_fid, paths

    def _share_access_error(self, share_url: str, passcode: str) -> int:
        # 百度公开分享无须提取码，验证接口可能返回 4。
        response = self._api_access_shared(share_url, passcode)
        if not isinstance(response, dict) or not {"errno", "error_code"}.intersection(response):
            return 1
        errno = int(response.get("errno") or response.get("error_code") or 0)
        return 0 if errno == 4 and not passcode else errno

    def get_stoken(self, pwd_id: str, passcode: str = "") -> Dict:
        """获取分享令牌（验证分享链接有效性）"""
        if not self._session:
            return {"status": 500, "code": 1, "message": "百度网盘客户端未初始化"}

        try:
            share_url = f"https://pan.baidu.com/s/{pwd_id}"
            if errno := self._share_access_error(share_url, passcode):
                return {"status": 400, "code": errno, "message": self._get_error_message(errno)}
            return {
                "status": 200,
                "code": 0,
                "data": {
                    "stoken": f"{pwd_id}:{passcode}",
                    "share_id": pwd_id,
                },
                "message": "success",
            }
        except Exception as e:
            error_msg = str(e)
            logger.error(f"[Baidu] 访问分享失败: {error_msg}")
            errno_match = re.search(r"errno[=:]?\s*(-?\d+)", error_msg)
            if errno_match:
                errno = int(errno_match.group(1))
                return {
                    "status": 400,
                    "code": errno,
                    "message": self._get_error_message(errno),
                }

        return {"status": 400, "code": 1, "message": "分享链接无效或已失效"}

    def _list_shared_directory(self, path, uk, share_id):
        return self._list_pages(
            lambda page: self._api_list_shared_paths(path, uk, share_id, page=page),
            100, "fs_id",
        )["list"]

    def _get_item_path(self, item: Dict) -> str:
        """从 item 中获取路径"""
        if "path" in item:
            return item["path"]
        parent_path = item.get("parent_path", "")
        if parent_path:
            parent_path = unquote(parent_path)
        server_filename = item.get("server_filename", "")
        if parent_path:
            return f"{parent_path}/{server_filename}"
        return server_filename

    def _bfs_share_tree(
        self,
        file_list: List[Dict],
        uk: int,
        share_id: int,
        bdstoken: str,
        target_fid: str,
        max_depth: int = 32,
    ) -> Tuple[str, List[Dict]]:
        """
        在分享目录树中 BFS 查找 target_fid (fs_id)。

        Returns:
            (path_string, breadcrumb) 其中 breadcrumb 格式为
            [{"fid": "...", "file_name": "..."}, ...]
            未找到时返回 ("", [])
        """
        # 先检查根级条目
        for item in file_list:
            fs_id = str(item.get("fs_id", ""))
            if fs_id == target_fid:
                path = self._get_item_path(item)
                filename = item.get("server_filename", path.split("/")[-1])
                return path, [{"fid": fs_id, "file_name": filename}]

        # BFS 队列: [(目录路径, 累计面包屑)]
        queue: List[Tuple[str, List[Dict]]] = []
        for item in file_list:
            if item.get("isdir") == 1:
                path = self._get_item_path(item)
                fs_id = str(item.get("fs_id", ""))
                filename = item.get("server_filename", path.split("/")[-1])
                queue.append((path, [{"fid": fs_id, "file_name": filename}]))

        visited = set()
        for _ in range(max_depth):
            next_queue: List[Tuple[str, List[Dict]]] = []
            for current_path, current_breadcrumb in queue:
                if current_path in visited:
                    continue
                if len(visited) >= 256:
                    raise ValueError("分享目录过多，无法核对指定目录，请缩小分享范围")
                visited.add(current_path)
                try:
                    items = self._list_shared_directory(current_path, uk, share_id)
                except Exception as exc:
                    raise ValueError("百度分享子目录读取不完整，无法定位指定目录") from exc

                for item in items:
                    item_fid = str(item.get("fs_id", ""))
                    item_name = item.get("server_filename", "")
                    item_path = self._get_item_path(item)
                    new_breadcrumb = current_breadcrumb + [
                        {"fid": item_fid, "file_name": item_name}
                    ]
                    if item_fid == target_fid:
                        return item_path, new_breadcrumb
                    if item.get("isdir") == 1:
                        next_queue.append((item_path, new_breadcrumb))

            if not next_queue:
                break
            queue = next_queue

        logger.warning(
            f"[Baidu] 分享目录树中未找到 fid={target_fid}，深度限制={max_depth}"
        )
        return "", []

    def _resolve_share_path(
        self,
        share_url: str,
        cid: str,
    ) -> List[Dict]:
        """
        在分享目录树中 BFS 查找 cid 的完整路径（面包屑）。
        返回格式与 Quark full_path 一致: [{"fid": "...", "file_name": "..."}]
        """
        if not cid or cid in ("0", "/"):
            return []
        if not self._session:
            return []

        try:
            shared_data = self._api_shared_paths(share_url)
            if not shared_data:
                return []

            uk = shared_data.get("share_uk") or shared_data.get("uk")
            if uk:
                uk = int(uk)
            share_id = shared_data.get("shareid")
            bdstoken = shared_data.get("bdstoken", "")

            file_list = shared_data.get("file_list", [])
            if isinstance(file_list, dict):
                file_list = file_list.get("list", [])

            if not file_list:
                return []

            _, breadcrumb = self._bfs_share_tree(
                file_list, uk, share_id, bdstoken, cid
            )
            return breadcrumb
        except Exception as e:
            logger.error(f"[Baidu] _resolve_share_path 失败: {e}")
            return []

    def get_detail(
        self,
        pwd_id: str,
        stoken: str,
        pdir_fid: str,
        _fetch_share: int = 0,
        fetch_share_full_path: int = 0,
    ) -> Dict:
        """获取分享文件详情列表"""
        if not self._session:
            return {"code": 1, "message": "百度网盘客户端未初始化", "data": {"list": []}}

        try:
            parts = stoken.split(":") if stoken else [pwd_id, ""]
            share_id = parts[0]
            passcode = parts[1] if len(parts) > 1 else ""

            share_url = f"https://pan.baidu.com/s/{share_id}"
            if errno := self._share_access_error(share_url, passcode):
                return {"code": errno, "message": self._get_error_message(errno), "data": {"list": []}}

            # 获取分享数据
            shared_data = self._api_shared_paths(share_url)
            if not shared_data:
                return {
                    "code": 0,
                    "message": "success",
                    "data": {"list": [], "full_path": []},
                    "metadata": {"_total": 0},
                }

            uk = shared_data.get("share_uk") or shared_data.get("uk")
            if uk:
                uk = int(uk)
            share_id_num = shared_data.get("shareid")
            bdstoken = shared_data.get("bdstoken", "")

            file_list = shared_data.get("file_list", [])
            if isinstance(file_list, dict):
                file_list = file_list.get("list", [])

            if not file_list:
                return {
                    "code": 0,
                    "message": "success",
                    "data": {"list": [], "full_path": []},
                    "metadata": {"_total": 0},
                }

            # 解析 pdir_fid
            is_root = not pdir_fid or pdir_fid in ("0", "/")
            remote_path = ""
            full_path = []

            if is_root:
                # 根目录使用第一个文件的路径的父目录
                first_item = file_list[0]
                first_path = self._get_item_path(first_item)
                remote_path = "/".join(first_path.split("/")[:-1]) or "/"
            elif pdir_fid.startswith("/"):
                remote_path = pdir_fid
            elif pdir_fid.isdigit():
                # 通过 BFS 一次性获取路径和面包屑
                path_str, breadcrumb = self._bfs_share_tree(
                    file_list, uk, share_id_num, bdstoken, pdir_fid
                )
                if not path_str:
                    raise ValueError("无法定位分享子目录，请重新选择")
                remote_path = path_str
                if fetch_share_full_path:
                    full_path = breadcrumb
            else:
                raise ValueError("无法识别百度分享目录标识")

            # 获取文件列表
            if is_root:
                # 根目录直接使用 file_list
                folder_files = file_list
            else:
                # 子目录通过 API 获取
                folder_files = self._list_shared_directory(remote_path, uk, share_id_num)

            if not folder_files:
                return {
                    "code": 0,
                    "message": "success",
                    "data": {"list": [], "full_path": full_path},
                    "metadata": {"_total": 0},
                }

            # 转换文件列表
            result_list = [self._convert_shared_item(item) for item in folder_files]

            return {
                "code": 0,
                "message": "success",
                "data": {"list": result_list, "full_path": full_path},
                "metadata": {"_total": len(result_list)},
            }

        except Exception as e:
            logger.error(f"[Baidu] 获取分享详情失败: {e}")
            return {"code": 1, "message": f"获取分享详情失败: {e}", "data": {"list": []}}

    def _convert_shared_item(self, item: Dict) -> Dict:
        """转换百度分享文件项为统一格式"""
        is_dir = item.get("isdir") == 1
        fs_id = str(item.get("fs_id", ""))
        path = self._get_item_path(item)
        filename = item.get("server_filename") or path.split("/")[-1]

        return {
            "fid": fs_id,
            "file_name": filename,
            "file_type": 0 if is_dir else 1,
            "dir": is_dir,
            "size": item.get("size", 0),
            "updated_at": item.get("server_mtime", 0),
            "share_fid_token": fs_id,
            "path": path,
        }
