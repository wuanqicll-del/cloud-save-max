"""
迅雷网盘适配器
基于 xinyue-search 项目的 API 实现方式
使用 requests 直接调用迅雷网盘 API
"""

import json
import time
import logging
from typing import Dict, List

from .client import (
    API_BASE,
    AUTH_BASE as AUTH_BASE,
    CLIENT_ID as CLIENT_ID,
    XUNLEI_UA as XUNLEI_UA,
    XUNLEI_HEADERS as XUNLEI_HEADERS,
    DEVICE_ID as DEVICE_ID,
    CAPTCHA_SIGN as CAPTCHA_SIGN,
    CAPTCHA_TIMESTAMP as CAPTCHA_TIMESTAMP,
    FILE_LIST_FILTERS as FILE_LIST_FILTERS,
    ERROR_CODES as ERROR_CODES,
    set_config_saver as set_config_saver,
)
from .files import XunleiFiles
from .shares import XunleiShares

logger = logging.getLogger(__name__)


class XunleiAdapter(XunleiFiles, XunleiShares):
    """迅雷网盘适配器"""

    DRIVE_TYPE = "xunlei"
    DRIVE_NAME = "迅雷网盘"
    CONFIG_FORMAT = "raw"
    default_config = {
        "refresh_token": "",
    }
    config_fields = [
        {
            "key": "refresh_token",
            "label": "Refresh Token",
            "description": "迅雷网盘刷新令牌；系统内部仍兼容存入原有 cookie 字段。",
            "input_type": "textarea",
            "required": True,
            "secret": True,
            "placeholder": "refresh_token",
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
        if not self._ensure_tokens_valid():
            return {"code": 1, "message": "Token 无效", "data": {}}

        try:
            parent_id = to_pdir_fid if to_pdir_fid and str(to_pdir_fid) != "0" else ""

            body = {
                "parent_id": parent_id,
                "share_id": pwd_id,
                "pass_code_token": stoken,
                "file_ids": fid_token_list,
                "ancestor_ids": [],
                "specify_parent_id": True,
            }

            result = self._request("POST", f"{API_BASE}/drive/v1/share/restore", body=body)

            if self._has_error(result):
                msg = self._get_error_message(result)
                return {"code": 1, "message": msg, "data": {}}

            # 提取 task_id
            task_id = result.get("restore_task_id", "")
            if not task_id:
                # 没有 task_id 说明是同步完成的
                return {
                    "code": 0,
                    "message": "success",
                    "data": {
                        "task_id": f"xunlei_sync_{pwd_id}",
                        "_sync": True,
                    },
                }

            return {
                "code": 0,
                "message": "success",
                "data": {
                    "task_id": task_id,
                },
            }

        except Exception as e:
            logger.error(f"[Xunlei] 转存失败: {e}")
            return {"code": 1, "message": str(e), "data": {}}

    def query_task(self, task_id: str) -> Dict:
        """查询任务状态"""
        # 同步任务直接返回成功
        if task_id.startswith("xunlei_sync_"):
            return {
                "status": 200,
                "code": 0,
                "data": {"status": 2, "task_title": "转存文件"},
                "message": "success",
            }

        retry_index = 0
        max_retries = 60

        while retry_index < max_retries:
            try:
                result = self._request("GET", f"{API_BASE}/drive/v1/tasks/{task_id}")

                if self._has_error(result):
                    msg = self._get_error_message(result)
                    return {"status": 500, "code": 1, "message": msg, "data": {"status": 0}}

                progress = result.get("progress", 0)
                phase = result.get("phase", "")

                # 任务完成
                if progress == 100 or phase == "PHASE_TYPE_COMPLETE":
                    # 提取转存后的文件ID
                    save_as_top_fids = []
                    params = result.get("params", {})
                    trace_ids_str = params.get("trace_file_ids", "")
                    if trace_ids_str:
                        try:
                            trace_data = json.loads(trace_ids_str)
                            if isinstance(trace_data, dict):
                                save_as_top_fids = list(trace_data.values())
                            elif isinstance(trace_data, list):
                                save_as_top_fids = trace_data
                        except Exception:
                            pass

                    return {
                        "status": 200,
                        "code": 0,
                        "data": {
                            "status": 2,
                            "task_title": result.get("name", "转存文件"),
                            "save_as": {"save_as_top_fids": save_as_top_fids},
                        },
                        "message": "success",
                    }

                # 任务失败
                if phase == "PHASE_TYPE_ERROR":
                    msg = result.get("message", "任务执行失败")
                    return {"status": 500, "code": 1, "message": msg, "data": {"status": -1}}

                # 任务进行中
                retry_index += 1
                time.sleep(0.5)

            except Exception as e:
                logger.error(f"[Xunlei] 查询任务失败: {e}")
                return {"status": 500, "code": 1, "message": str(e), "data": {"status": 0}}

        return {
            "status": 500,
            "code": 1,
            "message": "任务查询超时",
            "data": {"status": 0},
        }
