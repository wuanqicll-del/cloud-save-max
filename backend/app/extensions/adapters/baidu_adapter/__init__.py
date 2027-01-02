"""
百度网盘适配器
基于 requests 直接调用百度网盘 API 实现
参考 BaiduPCS-Py 项目的实现方式
"""

import re
import time
import logging
from typing import Dict, List

from .client import (
    PCS_BAIDU_COM as PCS_BAIDU_COM,
    PAN_BAIDU_COM as PAN_BAIDU_COM,
    PCS_UA as PCS_UA,
    PAN_UA as PAN_UA,
    PCS_HEADERS as PCS_HEADERS,
    PAN_HEADERS as PAN_HEADERS,
    PCS_APP_ID as PCS_APP_ID,
    PAN_APP_ID as PAN_APP_ID,
    PcsNode as PcsNode,
    PanNode as PanNode,
)
from .files import BaiduFiles
from .shares import BaiduShares

logger = logging.getLogger(__name__)


def saved_name_key(name: str) -> str:
    return re.sub(r'[^\w\s.]', '', name)


class BaiduAdapter(BaiduFiles, BaiduShares):
    """百度网盘适配器"""

    DRIVE_TYPE = "baidu"
    DRIVE_NAME = "百度网盘"
    CONFIG_FORMAT = "raw"
    default_config = {
        "cookie": "",
    }
    config_fields = [
        {
            "key": "cookie",
            "label": "Cookie",
            "description": "百度网盘登录 Cookie 原文，通常至少需要 BDUSS 与 STOKEN。",
            "input_type": "textarea",
            "required": True,
            "secret": True,
            "placeholder": "BDUSS=...; STOKEN=...",
        }
    ]

    def save_file(
        self,
        fid_list: List[str],
        fid_token_list: List[str],
        to_pdir_fid: str,
        pwd_id: str,
        stoken: str,
        file_names: List[str] = None,
    ) -> Dict:
        """转存文件到指定目录"""
        if not self._session:
            return {"code": 1, "message": "百度网盘客户端未初始化", "data": {}}

        try:
            parts = stoken.split(":") if stoken else [pwd_id, ""]
            share_id = parts[0]
            passcode = parts[1] if len(parts) > 1 else ""

            share_url = f"https://pan.baidu.com/s/{share_id}"
            remote_dir = self._resolve_fid_to_path(to_pdir_fid if to_pdir_fid else "0")
            if not remote_dir or (remote_dir == '/' and to_pdir_fid not in ('0', '/')):
                return {"code": 1, "message": "无法定位目标目录，已停止转存", "data": {}}

            # --- 记录转存前目标目录的文件列表 ---
            before_dir = self.ls_dir(remote_dir)
            existing = (before_dir.get("data") or {}).get("list")
            if (before_dir.get("code") not in (0, "0") or not isinstance(existing, list)
                    or any(not isinstance(item, dict) or not item.get("fid") for item in existing)):
                return {"code": 1, "message": "无法核对转存前的目标目录，已停止转存", "data": {}}
            before_items = {item["fid"] for item in existing}

            # 访问分享并获取元数据
            errno, shared_data = self._open_share(share_url, passcode)
            if errno:
                return {"code": errno, "message": self._get_error_message(errno), "data": {}}

            uk = shared_data.get("share_uk") or shared_data.get("uk")
            if uk:
                uk = int(uk)
            share_id_num = shared_data.get("shareid")
            if not uk or not share_id_num:
                return {"code": 1, "message": "分享信息不完整，已停止转存", "data": {}}
            bdstoken = shared_data.get("bdstoken", "")

            # 转存文件
            fs_ids = [int(fid) for fid in fid_token_list if fid and fid.isdigit()]

            result = self._api_transfer_shared_paths(
                remote_dir, fs_ids, uk, share_id_num, bdstoken, share_url
            )

            # Keep the batch error first while collecting per-file failures.
            items = result.get("info")
            rows = [result, *items] if isinstance(items, list) else [result]
            errors = {}
            for row in rows:
                if not isinstance(row, dict):
                    continue
                try:
                    errno = int(row.get("errno") or 0) or int(row.get("error_code") or 0)
                except (TypeError, ValueError):
                    errno = 1
                if errno:
                    errors[errno] = self._get_error_message(errno)
            if errors:
                logger.error("[Baidu] 转存失败: %s", errors)
                return {"code": next(iter(errors)), "message": "，".join(errors.values()), "data": {}}

            # --- 转存后列目录，按文件名建立新 fid 映射 ---
            time.sleep(5)
            name_to_new_fid = {}  # {file_name: new_fid}
            try:
                after_dir = self.ls_dir(remote_dir)
                if after_dir.get("code") == 0:
                    for item in after_dir.get("data", {}).get("list", []):
                        fid = item.get("fid", "")
                        fname = item.get("file_name", "")
                        # 只记录新增的文件（不在转存前的 fid 列表中）
                        if fid and fid not in before_items and not item.get('dir'):
                            name_to_new_fid[fname] = fid
            except Exception as e:
                logger.error(f"[Baidu] 转存后获取目录失败: {e}")

            # --- 按 file_names 顺序组装 save_as_top_fids ---
            saved_fids = []
            if file_names:
                for fname in file_names:
                    new_fid = name_to_new_fid.get(fname, "")
                    if new_fid:
                        saved_fids.append(new_fid)
                    else:
                        # Never pick an arbitrary path when sanitization collapses names.
                        key = saved_name_key(fname)
                        matches = [v for k, v in name_to_new_fid.items() if key and saved_name_key(k) == key]
                        if len(matches) != 1:
                            logger.warning(f"[Baidu] 无法唯一确定文件 '{fname}' 的新路径")
                        saved_fids.append(matches[0] if len(matches) == 1 else "")
            else:
                # 兼容旧调用方式：直接返回新增文件的 fid 列表
                saved_fids = list(name_to_new_fid.values())

            return {
                "code": 0,
                "message": "success",
                "data": {
                    "task_id": f"baidu_sync_{share_id}",
                    "save_as_top_fids": saved_fids,
                    "_sync": True,
                },
            }

        except Exception as e:
            error_msg = str(e)
            logger.error(f"[Baidu] 转存失败: {error_msg}")
            errno_match = re.search(r"errno[=:]?\s*(-?\d+)", error_msg)
            if errno_match:
                errno = int(errno_match.group(1))
                return {"code": errno, "message": self._get_error_message(errno), "data": {}}
            return {"code": 1, "message": f"转存失败: {error_msg}", "data": {}}

    def query_task(self, task_id: str) -> Dict:
        """查询任务状态（百度网盘转存是同步操作）"""
        return {
            "status": 200,
            "code": 0,
            "data": {
                "status": 2,  # 2 = 完成
                "task_title": "转存文件",
            },
            "message": "success",
        }
