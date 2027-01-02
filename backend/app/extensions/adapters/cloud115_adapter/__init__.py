"""
115网盘适配器
参考 CloudSaver 的 Cloud115Service 实现
"""

import re
import time
import logging
from typing import Dict, List

import requests

from .files import Cloud115Files
from .shares import Cloud115Shares

logger = logging.getLogger(__name__)


class Cloud115Adapter(Cloud115Files, Cloud115Shares):
    """115网盘适配器"""

    DRIVE_TYPE = "115"
    DRIVE_NAME = "115 网盘"

    CONFIG_FORMAT = "raw"
    default_config = {
        "cookie": "",
    }
    config_fields = [
        {
            "key": "cookie",
            "label": "Cookie",
            "description": "115 网盘登录 Cookie 原文。",
            "input_type": "textarea",
            "required": True,
            "secret": True,
            "placeholder": "UID=...; CID=...; SEID=...",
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
        """
        转存文件到指定目录。
        转存需要先访问分享页建立 session，再携带用户 cookie 执行 receive。
        转存后通过列目录获取新文件的真实 ID，并按文件名建立映射。

        Args:
            fid_list: 原始文件 fid 列表
            fid_token_list: 分享 token 列表
            to_pdir_fid: 目标目录 fid
            pwd_id: 分享 ID
            stoken: 分享 token
            file_names: 原始文件名列表（用于按文件名匹配新 fid）

        Returns:
            包含 save_as_top_fids（按 file_names 顺序排列的新 fid 列表）
        """
        parts = stoken.split(":") if stoken else [pwd_id, ""]
        share_code = parts[0]
        receive_code = parts[1] if len(parts) > 1 else ""

        # --- 记录转存前目标目录的文件列表 ---
        before_items = {}  # {fid: file_name}
        try:
            before_dir = self.ls_dir(to_pdir_fid if to_pdir_fid else "0")
            if before_dir.get("code") == 0:
                for item in before_dir.get("data", {}).get("list", []):
                    before_items[item.get("fid", "")] = item.get("file_name", "")
        except Exception:
            pass

        # --- 创建转存专用 session ---
        save_session = requests.Session()
        save_session.headers.update({
            "User-Agent": self.USER_AGENT,
            "Accept": "*/*",
            "Content-Type": "application/x-www-form-urlencoded;charset=UTF-8",
            "Origin": self.WEB_URL,
            "Referer": f"{self.WEB_URL}/s/{share_code}?password={receive_code}&",
        })
        # 先访问分享页获取 session cookie
        try:
            self._request(
                save_session,
                "GET",
                f"{self.WEB_URL}/s/{share_code}?password={receive_code}&",
                timeout=15,
            )
        except Exception as e:
            return {
                "code": 1,
                "message": f"访问分享页面失败: {e}",
                "data": {},
            }
        # 注入用户 cookie（转存需要登录态）
        for kv in self.cookie.split(";"):
            kv = kv.strip()
            if "=" in kv:
                k, v = kv.split("=", 1)
                save_session.cookies.set(k.strip(), v.strip())

        # --- 执行转存 ---
        url = f"{self.WEB_URL}/webapi/share/receive"
        data = {
            "cid": to_pdir_fid if to_pdir_fid else "0",
            "share_code": share_code,
            "receive_code": receive_code,
            "file_id": ",".join(fid_token_list),
        }
        errors = []
        try:
            resp = self._request(save_session, "POST", url, data=data, timeout=30)
            result = self._safe_json(resp)
            if not result.get("state"):
                errors.append(result.get("error", "转存失败"))
        except Exception as e:
            errors.append(str(e))

        if errors:
            return {"code": 1, "message": "; ".join(errors), "data": {}}

        # --- 转存后列目录，按文件名建立新 fid 映射 ---
        time.sleep(3)  # 等待115后端同步
        name_to_new_fid = {}  # {file_name: new_fid}
        try:
            after_dir = self.ls_dir(to_pdir_fid if to_pdir_fid else "0")
            if after_dir.get("code") == 0:
                for item in after_dir.get("data", {}).get("list", []):
                    fid = item.get("fid", "")
                    fname = item.get("file_name", "")
                    # 只记录新增的文件（不在转存前的 fid 列表中）
                    if fid and fid not in before_items:
                        name_to_new_fid[fname] = fid
        except Exception as e:
            logger.error(f"[115] 转存后获取目录失败: {e}")

        # --- 按 file_names 顺序组装 save_as_top_fids ---
        saved_fids = []
        if file_names:
            for fname in file_names:
                new_fid = name_to_new_fid.get(fname, "")
                if new_fid:
                    saved_fids.append(new_fid)
                else:
                    # 如果按文件名找不到，可能是文件名有特殊字符被改变
                    # 尝试模糊匹配（去除特殊字符后比较）
                    fname_clean = re.sub(r'[^\w\s\.]', '', fname)
                    found = False
                    for k, v in name_to_new_fid.items():
                        k_clean = re.sub(r'[^\w\s\.]', '', k)
                        if fname_clean == k_clean:
                            saved_fids.append(v)
                            found = True
                            break
                    if not found:
                        logger.warning(f"[115] 未找到文件 '{fname}' 的新 fid")
                        saved_fids.append("")  # 占位，保持索引对齐
        else:
            # 兼容旧调用方式：直接返回新增文件的 fid 列表
            saved_fids = list(name_to_new_fid.values())


        return {
            "code": 0,
            "message": "success",
            "data": {
                "task_id": f"115_sync_{int(time.time())}",
                "save_as_top_fids": saved_fids,
                "_sync": True,
            },
        }

    def query_task(self, task_id: str) -> Dict:
        """
        查询任务状态。
        115 的转存是同步的，直接返回成功。
        """
        return {
            "status": 200,
            "code": 0,
            "data": {
                "status": 2,
                "task_title": "转存文件",
                "save_as": {"save_as_top_fids": []},
            },
            "message": "success",
        }
