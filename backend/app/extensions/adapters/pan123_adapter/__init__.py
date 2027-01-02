"""
123网盘适配器
基于 123pan 的账号密码登录（Bearer token）与分享页接口实现
"""

import json
import random
import time
from typing import Dict, List

from .account import set_config_saver as set_config_saver
from .files import Pan123Files
from .shares import Pan123Shares


class Pan123Adapter(Pan123Files, Pan123Shares):
    DRIVE_TYPE = "123pan"
    DRIVE_NAME = "123 网盘"
    CONFIG_FORMAT = "kv"
    default_config = {
        "username": "",
        "password": "",
        "authorization": "",
        "protocol": "web",
        "deviceType": "M2007J20CI",
        "osVersion": "Android_10",
        "loginUuid": "",
        "name": "",
        "debug": False,
    }
    config_fields = [
        {
            "key": "username",
            "label": "用户名",
            "description": "123 网盘登录用户名。",
            "input_type": "text",
            "required": False,
            "secret": False,
            "placeholder": "",
        },
        {
            "key": "password",
            "label": "密码",
            "description": "123 网盘登录密码；如已填写 authorization 可留空。",
            "input_type": "password",
            "required": False,
            "secret": True,
            "placeholder": "",
        },
        {
            "key": "authorization",
            "label": "Authorization",
            "description": "已获取到的 Bearer Token；优先于用户名密码使用。",
            "input_type": "textarea",
            "required": False,
            "secret": True,
            "placeholder": "Bearer ...",
        },
        {
            "key": "protocol",
            "label": "协议",
            "description": "请求协议，常用 web。",
            "input_type": "text",
            "required": False,
            "secret": False,
            "placeholder": "web",
        },
        {
            "key": "deviceType",
            "label": "设备型号",
            "description": "可选，覆盖默认设备型号。",
            "input_type": "text",
            "required": False,
            "secret": False,
            "placeholder": "M2007J20CI",
        },
        {
            "key": "osVersion",
            "label": "系统版本",
            "description": "可选，覆盖默认系统版本。",
            "input_type": "text",
            "required": False,
            "secret": False,
            "placeholder": "Android_10",
        },
        {
            "key": "loginUuid",
            "label": "Login UUID",
            "description": "可选，不填时自动生成。",
            "input_type": "text",
            "required": False,
            "secret": False,
            "placeholder": "",
        },
        {
            "key": "name",
            "label": "账户别名",
            "description": "可选，用于区分多个 123 网盘账户。",
            "input_type": "text",
            "required": False,
            "secret": False,
            "placeholder": "",
        },
        {
            "key": "debug",
            "label": "调试模式",
            "description": "开启后输出更多调试日志。",
            "input_type": "switch",
            "required": False,
            "secret": False,
            "placeholder": "",
        },
    ]

    def _reuse_file(self, parent_fid: int, file_name: str, etag: str, size: int) -> Dict:
        if not self._ensure_login():
            return {"code": 401, "message": "未登录或登录失败", "data": None}
        if not etag:
            return {"code": 400, "message": "缺少 etag，无法执行秒传复用", "data": None}
        payload = {
            "driveId": 0,
            "etag": etag,
            "fileName": file_name,
            "parentFileId": parent_fid,
            "size": int(size),
            "type": 0,
            "duplicate": 0,
        }
        return self._request("POST", "/b/api/file/upload_request", json_data=payload, timeout=60)

    def _save_share_tree(
        self,
        share_key: str,
        share_pwd: str,
        share_file_id: int,
        share_file_name: str,
        share_is_dir: bool,
        share_etag: str,
        share_size: int,
        to_parent_fid: int,
        created_top_fids: List[str],
    ):
        if share_is_dir:
            created = self._mkdir_under(to_parent_fid, share_file_name)
            if created.get("code") != 0:
                raise RuntimeError(created.get("message", "创建目录失败"))
            info = (created.get("data") or {}).get("Info") or {}
            new_dir_id = int(info.get("FileId", 0))
            created_top_fids.append(str(new_dir_id))

            children = self._share_list(share_key, share_pwd, share_file_id)
            for child in children:
                is_dir = int(child.get("Type", 0)) == 1
                self._save_share_tree(
                    share_key=share_key,
                    share_pwd=share_pwd,
                    share_file_id=int(child.get("FileId", 0)),
                    share_file_name=child.get("FileName", ""),
                    share_is_dir=is_dir,
                    share_etag=child.get("Etag", ""),
                    share_size=int(child.get("Size", 0)),
                    to_parent_fid=new_dir_id,
                    created_top_fids=created_top_fids,
                )
            return

        reuse = self._reuse_file(to_parent_fid, share_file_name, share_etag, share_size)
        if reuse.get("code") != 0:
            raise RuntimeError(reuse.get("message", "转存失败"))
        info = (reuse.get("data") or {}).get("Info") or {}
        new_file_id = info.get("FileId")
        if new_file_id is not None:
            created_top_fids.append(str(new_file_id))

    def save_file(
        self,
        fid_list: List[str],
        fid_token_list: List[str],
        to_pdir_fid: str,
        pwd_id: str,
        stoken: str,
    ) -> Dict:
        if not self._ensure_login():
            return {"code": 401, "message": "未登录或登录失败", "data": None}
        try:
            to_parent = int(to_pdir_fid or 0)
        except Exception:
            to_parent = 0

        created_top_fids: List[str] = []
        for fid, token_str in zip(fid_list, fid_token_list):
            try:
                token = json.loads(token_str) if token_str else {}
            except Exception:
                token = {}
            share_file_id = int(token.get("file_id") or fid or 0)
            share_type = int(token.get("type", 0))
            share_is_dir = share_type == 1
            share_file_name = token.get("file_name") or ""
            share_etag = token.get("etag") or ""
            share_size = int(token.get("size") or 0)
            if not share_file_name:
                continue

            try:
                self._save_share_tree(
                    share_key=pwd_id,
                    share_pwd=stoken,
                    share_file_id=share_file_id,
                    share_file_name=share_file_name,
                    share_is_dir=share_is_dir,
                    share_etag=share_etag,
                    share_size=share_size,
                    to_parent_fid=to_parent,
                    created_top_fids=created_top_fids,
                )
            except Exception as e:
                return {"code": 500, "message": str(e), "data": None}

            time.sleep(random.uniform(0.05, 0.15))

        return {"code": 0, "message": "ok", "data": {"_sync": True, "save_as_top_fids": created_top_fids}}

    def query_task(self, task_id: str) -> Dict:
        return {"code": 0, "message": "ok", "data": {"save_as": {"save_as_top_fids": []}}}
