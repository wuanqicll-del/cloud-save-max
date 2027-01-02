"""
阿里云盘适配器
基于 requests 直接调用阿里云盘 API 实现
参考 aligo 项目的实现方式
"""

import logging
from typing import Dict, List

from .client import (
    API_HOST as API_HOST,
    AUTH_HOST as AUTH_HOST,
    PASSPORT_HOST as PASSPORT_HOST,
    OPEN_HOST as OPEN_HOST,
    CLIENT_ID as CLIENT_ID,
    ALIYUN_UA as ALIYUN_UA,
    UNI_HEADERS as UNI_HEADERS,
    V2_USER_GET as V2_USER_GET,
    V2_FILE_LIST as V2_FILE_LIST,
    ADRIVE_V3_FILE_LIST as ADRIVE_V3_FILE_LIST,
    V2_FILE_GET as V2_FILE_GET,
    V2_FILE_CREATE as V2_FILE_CREATE,
    V2_FILE_COPY as V2_FILE_COPY,
    V2_RECYCLEBIN_TRASH as V2_RECYCLEBIN_TRASH,
    V3_FILE_UPDATE as V3_FILE_UPDATE,
    V2_ACCOUNT_TOKEN as V2_ACCOUNT_TOKEN,
    ADRIVE_V2_SHARE_LINK_GET_SHARE_BY_ANONYMOUS as ADRIVE_V2_SHARE_LINK_GET_SHARE_BY_ANONYMOUS,
    V2_SHARE_LINK_GET_SHARE_TOKEN as V2_SHARE_LINK_GET_SHARE_TOKEN,
    ADRIVE_V2_FILE_LIST_BY_SHARE as ADRIVE_V2_FILE_LIST_BY_SHARE,
    ADRIVE_V2_FILE_GET_BY_SHARE as ADRIVE_V2_FILE_GET_BY_SHARE,
    ADRIVE_V2_BATCH,
    ADRIVE_V1_FILE_GET_PATH as ADRIVE_V1_FILE_GET_PATH,
    NEWLOGIN_QRCODE_GENERATE_DO as NEWLOGIN_QRCODE_GENERATE_DO,
    NEWLOGIN_QRCODE_QUERY_DO as NEWLOGIN_QRCODE_QUERY_DO,
    AliyunToken as AliyunToken,
    set_config_saver as set_config_saver,
)
from .files import AliyunFiles
from .shares import AliyunShares

logger = logging.getLogger(__name__)


class AliyunAdapter(AliyunFiles, AliyunShares):
    """阿里云盘适配器"""

    DRIVE_TYPE = "aliyun"
    DRIVE_NAME = "阿里云盘"
    CONFIG_FORMAT = "raw"
    default_config = {
        "refresh_token": "",
    }
    config_fields = [
        {
            "key": "refresh_token",
            "label": "Refresh Token",
            "description": "阿里云盘刷新令牌；系统内部仍兼容存入原有 cookie 字段。",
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
        if not self._ensure_token_valid():
            return {"code": 1, "message": "Token 无效", "data": {}}

        # 检查 token 和 drive_id 是否有效
        if not self._token:
            return {"code": 1, "message": "Token 未初始化", "data": {}}

        try:
            to_parent_id = to_pdir_fid if to_pdir_fid and str(to_pdir_fid) != "0" else "root"
            to_drive_id = str(self._token.default_drive_id) if self._token.default_drive_id else ""

            # 验证 drive_id 格式
            if not to_drive_id:
                return {"code": 1, "message": "未获取到 drive_id，请检查账户配置", "data": {}}


            # 批量转存
            requests_list = []
            for file_id in fid_token_list:
                requests_list.append({
                    "body": {
                        "file_id": file_id,
                        "share_id": pwd_id,
                        "to_parent_file_id": to_parent_id,
                        "to_drive_id": to_drive_id,
                        "auto_rename": True,
                    },
                    "headers": {"Content-Type": "application/json"},
                    "id": file_id,
                    "method": "POST",
                    "url": "/file/copy",
                })

            headers = {"x-share-token": stoken}
            body = {"requests": requests_list, "resource": "file"}

            resp = self._request("POST", ADRIVE_V2_BATCH, body=body, headers=headers)
            data = self._check_response(resp)

            if data.get("code"):
                return {
                    "code": 1,
                    "message": self._get_error_message(data.get("code")),
                    "data": {},
                }

            # 提取转存后的文件 ID
            saved_fids = []
            responses = data.get("responses", [])
            for resp_item in responses:
                if resp_item.get("status") in [200, 201, 202]:
                    body = resp_item.get("body", {})
                    saved_fids.append(body.get("file_id", ""))
                else:
                    saved_fids.append("")

            return {
                "code": 0,
                "message": "success",
                "data": {
                    "task_id": f"aliyun_sync_{pwd_id}",
                    "save_as_top_fids": saved_fids,
                    "_sync": True,
                },
            }
        except Exception as e:
            logger.error(f"[Aliyun] 转存失败: {e}")
            return {"code": 1, "message": str(e), "data": {}}

    def query_task(self, task_id: str) -> Dict:
        """查询任务状态（阿里云盘转存是同步操作）"""
        return {
            "status": 200,
            "code": 0,
            "data": {"status": 2, "task_title": "转存文件"},
            "message": "success",
        }
