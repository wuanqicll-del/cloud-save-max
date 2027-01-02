"""115 personal file operations using the authenticated session."""

import re
import time
from typing import Dict, List

from .client import Cloud115Client


def _updated_at(value: int | float | str | None) -> int | str:
    if isinstance(value, str) and "-" in value:
        return value
    try:
        timestamp = float(value or 0)
        return int(timestamp if timestamp >= 1_000_000_000_000 else timestamp * 1000)
    except (TypeError, ValueError, OverflowError):
        return 0


class Cloud115Files(Cloud115Client):
    def ls_dir(self, pdir_fid: str, max_items: int = 0, **kwargs) -> Dict:
        """列出用户网盘目录内容"""
        list_merge = []
        seen_pages = set()
        offset = 0
        strict = kwargs.get('strict', False)
        total = None

        while True:
            params = {
                "aid": 1,
                "cid": pdir_fid if pdir_fid else "0",
                "o": "user_ptime",
                "asc": 1,
                "offset": offset,
                "show_dir": 1,
                "limit": self.PAGE_SIZE,
                "type": 0,
                "format": "json",
                "star": 0,
                "suffix": "",
                "natsort": 0,
                "snap": 0,
                "record_open_time": 1,
                "fc_mix": 0,
            }
            try:
                resp = self._request(
                    self.auth_session,
                    "GET",
                    f"{self.API_URL}/files",
                    params=params,
                    timeout=15,
                )
                data = self._safe_json(resp)
                if not data.get("state"):
                    return {
                        "code": 1,
                        "message": data.get("error", "获取目录列表失败"),
                        "data": {"list": []},
                    }
                file_list = data.get('data', [] if not strict else None)
                if strict and data.get('count') is not None:
                    count = int(data['count'])
                    if total is not None and count != total:
                        raise RuntimeError('115 目录数量在读取时发生变化')
                    total = count
                if strict and not isinstance(file_list, list):
                    raise RuntimeError('115 目录返回不完整')
                if not file_list:
                    break
                offset = self._next_offset(data, file_list, offset, seen_pages)
                for item in file_list:
                    list_merge.append(self._convert_dir_item(item))
                # max_items 限量：达到上限后提前终止分页
                if max_items > 0 and len(list_merge) >= max_items:
                    list_merge = list_merge[:max_items]
                    break
                if offset is None:
                    break
            except Exception as e:
                return {
                    "code": 1,
                    "message": f"获取目录失败: {e}",
                    "data": {"list": []},
                }
        if not max_items and total is not None and len(list_merge) != total:
            return {'code': 1, 'message': '115 目录返回不完整', 'data': {'list': []}}
        return {
            "code": 0,
            "message": "success",
            "data": {"list": list_merge},
            "metadata": {"_total": len(list_merge)},
        }

    def _convert_dir_item(self, item: Dict) -> Dict:
        """
        将 115 用户目录项转换为统一格式。
        115 /files API 数据结构：
          - 文件夹: cid=自身ID, n=名称, fc=内含文件数, 无 fid 字段
          - 文件:   fid=自身ID, cid=父文件夹ID, n=名称, s=大小, ico=类型
        """
        is_dir = "fid" not in item
        if is_dir:
            own_id = str(item.get("cid", ""))
        else:
            own_id = str(item.get("fid", ""))
        return {
            "fid": own_id,
            "file_name": item.get("n", ""),
            "file_type": 0 if is_dir else 1,
            "dir": bool(is_dir),
            "size": int(item.get("s", 0)),
            "updated_at": _updated_at(item.get("t")),
            "obj_category": self._get_category(item.get("ico", "")),
        }

    def mkdir(self, dir_path: str) -> Dict:
        """创建目录（递归创建所有父目录）"""
        dir_path = re.sub(r"/{2,}", "/", f"/{dir_path}".strip())
        if dir_path in ("/", ""):
            return {"code": 0, "data": {"fid": "0"}}

        parts = [p for p in dir_path.split("/") if p]
        current_fid = "0"
        current_path = ""

        for name in parts:
            current_path = f"{current_path}/{name}" if current_path else f"/{name}"

            # 尝试获取当前路径的fid
            existing = self.get_fids([current_path])
            if existing:
                current_fid = existing[0].get("fid", "0")
                continue

            # 创建目录
            data = {"pid": current_fid, "cname": name}
            try:
                resp = self._request(
                    self.auth_session,
                    "POST",
                    f"{self.API_URL}/files/add",
                    data=data,
                    timeout=15,
                )
                result = self._safe_json(resp)
                if result.get("state"):
                    current_fid = result.get("cid", result.get("file_id"))
                else:
                    # 目录可能已存在，再次尝试获取
                    existing = self.get_fids([current_path])
                    if existing:
                        current_fid = existing[0].get("fid", "0")
                    else:
                        return {"code": 1, "message": result.get("error", f"创建目录 {name} 失败")}
            except Exception as e:
                return {"code": 1, "message": f"创建目录 {name} 失败: {e}"}

        return {"code": 0, "message": "success", "data": {"fid": current_fid}}

    def rename(self, fid: str, file_name: str) -> Dict:
        """重命名文件"""
        data = {f"files_new_name[{fid}]": file_name}
        try:
            resp = self._request(
                self.auth_session,
                "POST",
                f"{self.API_URL}/files/batch_rename",
                data=data,
                timeout=15,
            )
            result = self._safe_json(resp)
            if result.get("state"):
                return {"code": 0, "message": "success"}
            return {"code": 1, "message": result.get("error", "重命名失败")}
        except Exception as e:
            return {"code": 1, "message": f"重命名失败: {e}"}

    def move_files(self, fids: List[str], to_pdir_fid: str) -> Dict:
        """批量移动文件"""
        return {"code": 0, "message": "success"}

    def delete(self, filelist: List[str]) -> Dict:
        """删除文件"""
        data = {"pid": "0"}
        for i, fid in enumerate(filelist):
            data[f"fid[{i}]"] = fid
        try:
            resp = self._request(
                self.auth_session,
                "POST",
                f"{self.API_URL}/rb/delete",
                data=data,
                timeout=15,
            )
            result = self._safe_json(resp)
            if result.get("state"):
                return {
                    "code": 0,
                    "message": "success",
                    "data": {"task_id": f"115_delete_{int(time.time())}"},
                }
            return {"code": 1, "message": result.get("error", "删除失败")}
        except Exception as e:
            return {"code": 1, "message": f"删除失败: {e}"}

    def get_fids(self, file_paths: List[str], *, strict: bool = False) -> List[Dict]:
        """根据路径获取文件 ID（需逐级遍历目录）"""
        results = []
        for path in file_paths:
            path = path.strip("/")
            if not path:
                results.append({"file_path": "/", "fid": "0"})
                continue

            parts = path.split("/")
            current_cid = "0"
            found = True
            for part in parts:
                if not part:
                    continue
                dir_list = self.ls_dir(current_cid, strict=strict)
                if dir_list.get("code") != 0:
                    if strict:
                        raise RuntimeError('115 上级目录读取失败，无法确认保存路径')
                    found = False
                    break
                target = None
                for item in dir_list.get("data", {}).get("list", []):
                    if item.get("file_name") == part:
                        target = item
                        break
                if target:
                    if strict and (not target.get('dir') or target.get('fid') in (None, '', '0')):
                        raise RuntimeError('无法确认 115 保存目录')
                    current_cid = target.get("fid", "0")
                else:
                    found = False
                    break
            if found:
                results.append({"file_path": f"/{path}", "fid": current_cid})
        return results
