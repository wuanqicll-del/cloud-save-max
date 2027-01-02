"""Baidu personal drive paths and file operations."""

import time
import logging
from typing import Dict, List

from .account import BaiduAccount
from .client import bounded_listing

logger = logging.getLogger(__package__)


class BaiduFiles(BaiduAccount):
    @bounded_listing()
    def _resolve_fid_to_path(self, fid: str) -> str:
        """
        将 fid 解析为百度网盘 API 可用的路径。

        fid 可能是:
            pass
        - 路径字符串（以 / 开头），直接返回
        - "0" 或空，表示根目录，返回 /
        - fs_id（纯数字字符串），通过逐级遍历目录树查找
        """
        if not fid or fid == "0":
            return "/"
        if fid.startswith("/"):
            return fid
        if not fid.isdigit():
            logger.warning(f"[Baidu] fid={fid} 格式无法识别")
            return "/"
        if not self._session:
            return "/"

        # BFS: 从根目录逐级遍历
        dirs_to_search = ["/"]
        max_depth = 10

        for _ in range(max_depth):
            next_dirs = []
            for current_dir in dirs_to_search:
                try:
                    info = self._api_list(current_dir)
                    items = info.get("list", [])
                except Exception as exc:
                    raise ValueError(f"无法核对百度目标目录：{exc}") from exc

                for item in items:
                    if str(item.get("fs_id")) == fid:
                        path = item.get("path", "")
                        return path
                    if item.get("isdir") == 1:
                        next_dirs.append(item.get("path", ""))
                time.sleep(0.5)
            if not next_dirs:
                break
            dirs_to_search = next_dirs

        logger.warning(f"[Baidu] 遍历目录树后仍未找到 fid={fid} 对应的路径")
        return "/"

    @bounded_listing()
    def ls_dir(self, pdir_fid: str, max_items: int = 0, **kwargs) -> Dict:
        """列出用户网盘目录内容"""
        if not self._session:
            return {"code": 1, "message": "百度网盘客户端未初始化", "data": {"list": []}}

        try:
            remote_path = self._resolve_fid_to_path(str(pdir_fid) if pdir_fid else "0")
            info = self._api_list(remote_path)

            if info.get("errno"):
                return {
                    "code": info.get("errno"),
                    "message": self._get_error_message(info.get("errno")),
                    "data": {"list": []},
                }

            file_list = []
            for item in info.get("list", []):
                fs_id = str(item.get("fs_id", ""))
                path = item.get("path", "")
                server_filename = path.split("/")[-1]
                is_dir = item.get("isdir") == 1

                file_info = {
                    "fid": path,  # 使用 path 作为 fid
                    "file_name": server_filename,
                    "file_type": 0 if is_dir else 1,
                    "dir": is_dir,
                    "size": item.get("size", 0),
                    "updated_at": item.get("server_mtime", 0),
                    "share_fid_token": fs_id,
                    "path": path,
                }
                file_list.append(file_info)

            return {
                "code": 0,
                "message": "success",
                "data": {"list": file_list},
                "metadata": {"_total": len(file_list)},
            }

        except Exception as e:
            logger.error(f"[Baidu] 列出目录失败: {e}")
            return {"code": 1, "message": f"列出目录失败: {e}", "data": {"list": []}}

    def mkdir(self, dir_path: str) -> Dict:
        """创建目录"""
        if not self._session:
            return {"code": 1, "message": "百度网盘客户端未初始化"}

        try:
            if not dir_path.startswith("/"):
                dir_path = "/" + dir_path

            info = self._api_makedir(dir_path)

            if info.get("errno") and info.get("errno") != 0:
                errno = info.get("errno")
                # 目录已存在也算成功
                if errno == 31061:
                    dir_name = dir_path.rstrip("/").split("/")[-1]
                    return {
                        "code": 0,
                        "message": "目录已存在",
                        "data": {"fid": dir_path, "file_name": dir_name},
                    }
                return {"code": errno, "message": self._get_error_message(errno)}

            dir_name = dir_path.rstrip("/").split("/")[-1]
            return {
                "code": 0,
                "message": "success",
                "data": {"fid": dir_path, "file_name": dir_name},
            }

        except Exception as e:
            error_msg = str(e)
            logger.error(f"[Baidu] 创建目录失败: {error_msg}")
            if "31061" in error_msg or "already" in error_msg.lower():
                dir_name = dir_path.rstrip("/").split("/")[-1]
                return {
                    "code": 0,
                    "message": "目录已存在",
                    "data": {"fid": dir_path, "file_name": dir_name},
                }
            return {"code": 1, "message": f"创建目录失败: {error_msg}"}

    def rename(self, fid: str, file_name: str) -> Dict:
        """重命名文件"""
        if not self._session:
            return {"code": 1, "message": "百度网盘客户端未初始化"}

        try:
            old_path = self._resolve_fid_to_path(fid)
            if old_path == "/":
                return {"code": 1, "message": "未找到文件路径，请先刷新目录"}

            parent_path = "/".join(old_path.rstrip("/").split("/")[:-1]) or "/"
            new_path = f"{parent_path}/{file_name}"

            param = [{"from": old_path, "to": new_path}]
            info = self._api_file_operate("move", param)

            if info.get("errno") and info.get("errno") != 0:
                errno = info.get("errno")
                return {"code": errno, "message": self._get_error_message(errno)}

            return {"code": 0, "message": "success"}

        except Exception as e:
            logger.error(f"[Baidu] 重命名失败: {e}")
            return {"code": 1, "message": f"重命名失败: {e}"}

    def delete(self, filelist: List[str]) -> Dict:
        """删除文件"""
        if not self._session:
            return {"code": 1, "message": "百度网盘客户端未初始化"}

        try:
            paths = []
            for fid in filelist:
                path = self._resolve_fid_to_path(fid)
                if path != "/":
                    paths.append(path)

            if not paths:
                return {"code": 1, "message": "未找到要删除的文件"}

            param = [{"path": p} for p in paths]
            info = self._api_file_operate("delete", param)

            if info.get("errno") and info.get("errno") != 0:
                errno = info.get("errno")
                return {"code": errno, "message": self._get_error_message(errno)}

            return {"code": 0, "message": "success"}

        except Exception as e:
            logger.error(f"[Baidu] 删除失败: {e}")
            return {"code": 1, "message": f"删除失败: {e}"}

    def get_fids(self, file_paths: List[str]) -> List[Dict]:
        """根据路径获取文件 ID"""
        if not self._session:
            return []

        results = []
        for path in file_paths:
            if not path or path == "/":
                results.append({"file_path": "/", "fid": "/"})
                continue

            path = path.strip()
            if not path.startswith("/"):
                path = "/" + path

            try:
                parent_path = "/".join(path.rstrip("/").split("/")[:-1]) or "/"
                target_name = path.rstrip("/").split("/")[-1]
                info = self._api_list(parent_path)

                for item in info.get("list", []):
                    item_path = item.get("path", "")
                    if item_path.split("/")[-1] == target_name:
                        results.append({"file_path": path, "fid": path})
                        break
            except Exception:
                pass

        return results
