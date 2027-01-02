"""115 public share browsing with a separate cookie jar."""

import re
import logging
from typing import Dict, List, Tuple, Optional, Any

import requests

from .client import Cloud115Client

logger = logging.getLogger(__package__)


class Cloud115Shares(Cloud115Client):
    def extract_url(self, url: str) -> Tuple[Optional[str], str, Any, List]:
        """
        解析 115 分享链接。
        支持域名: 115.com, 115cdn.com, anxia.com
        """
        match_code = re.search(r"(?:115|anxia|115cdn)\.com/s/([^?#\s&]+)", url)
        share_code = match_code.group(1) if match_code else None
        pdir_fid = 0

        # 提取密码
        passcode = ""
        match_pwd = re.search(r"password=([^&#\s]+)", url)
        if match_pwd:
            passcode = match_pwd.group(1)
        else:
            match_hash = re.search(r"#([^&#\s/]+)", url)
            if match_hash:
                passcode = match_hash.group(1)

        # 提取子目录 ID（去除可能的尾部参数）
        if "#/list/share/" in url:
            raw_fid = url.split("#/list/share/")[-1]
            match_fid = re.match(r"(\w+)", raw_fid)
            if match_fid:
                pdir_fid = match_fid.group(1)

        return share_code, passcode, pdir_fid, []

    def _create_share_session(self, share_code: str, receive_code: str = ""):
        """
        创建用于浏览分享链接的独立空 session（不携带用户 cookie）。
        先访问分享页面获取必要的 session cookie，然后用它来请求分享 API。
        """
        share_session = requests.Session()
        share_session.headers.update({
            "User-Agent": self.USER_AGENT,
            "Accept": "*/*",
            "Content-Type": "application/x-www-form-urlencoded",
            "Referer": f"{self.WEB_URL}/s/{share_code}",
        })
        # 访问分享页面获取 session cookie
        try:
            self._request(
                share_session,
                "GET",
                f"{self.WEB_URL}/s/{share_code}?password={receive_code}&",
                timeout=15,
            )
        except Exception as e:
            logger.warning(f"[115] 访问分享页面失败: {e}")
        return share_session

    def get_stoken(self, pwd_id: str, passcode: str = "") -> Dict:
        """
        获取分享信息。
        pwd_id  = share_code
        passcode = receive_code
        使用独立空 session 访问，不携带用户 cookie。
        """
        share_session = self._create_share_session(pwd_id, passcode)
        url = (
            f"{self.WEB_URL}/webapi/share/snap"
            f"?share_code={pwd_id}&offset=0&limit=20&asc=0"
            f"&cid=0&receive_code={passcode}&format=json"
        )
        try:
            resp = self._request(share_session, "GET", url, timeout=15)
            data = self._safe_json(resp)
            if data.get("data", {}).get("shareinfo",{}).get("forbid_reason"):
                return {
                "status": 400,
                "code": 1,
                "message": data.get("data", {}).get("shareinfo",{}).get("forbid_reason","分享链接无效或已失效"),
            }
            if data.get("state") and data.get("data", {}).get("list"):
                return {
                    "status": 200,
                    "code": 0,
                    "data": {
                        "stoken": f"{pwd_id}:{passcode}",
                        "share_code": pwd_id,
                        "receive_code": passcode,
                    },
                    "message": "success",
                }
            return {
                "status": 400,
                "code": 1,
                "message": data.get("error", "分享链接无效或已失效"),
            }
        except Exception as e:
            return {"status": 500, "code": 1, "message": f"网络异常: {e}"}

    def get_detail(
        self,
        pwd_id: str,
        stoken: str,
        pdir_fid: str,
        _fetch_share: int = 0,
        fetch_share_full_path: int = 0,
    ) -> Dict:
        """
        获取分享文件详情。
        使用独立空 session 访问，不携带用户 cookie。
        """
        parts = stoken.split(":") if stoken else [pwd_id, ""]
        share_code = parts[0]
        receive_code = parts[1] if len(parts) > 1 else ""
        cid = pdir_fid if pdir_fid and str(pdir_fid) != "0" else ""

        share_session = self._create_share_session(share_code, receive_code)

        # 当请求了完整路径且 cid 不为根时，通过 BFS 解析路径
        full_path = []
        if cid and fetch_share_full_path:
            full_path = self._resolve_share_path(
                share_session, share_code, receive_code, cid
            )

        list_merge = []
        offset = 0
        seen_pages = set()

        while True:
            url = (
                f"{self.WEB_URL}/webapi/share/snap"
                f"?share_code={share_code}&offset={offset}&limit={self.PAGE_SIZE}"
                f"&asc=0&cid={cid}&receive_code={receive_code}&format=json"
            )
            try:
                resp = self._request(share_session, "GET", url, timeout=15)
                data = self._safe_json(resp)
                if not data.get("state"):
                    return {
                        "code": 1,
                        "message": data.get("error", "获取分享信息失败"),
                        "data": {"list": []},
                    }
                file_list = data.get("data", {}).get("list", [])
                if not file_list:
                    break
                offset = self._next_offset(data['data'], file_list, offset, seen_pages)
                for item in file_list:
                    list_merge.append(self._convert_share_item(item))
                if offset is None:
                    break
            except Exception as e:
                return {
                    "code": 1,
                    "message": f"获取分享详情失败: {e}",
                    "data": {"list": []},
                }

        return {
            "code": 0,
            "message": "success",
            "data": {
                "list": list_merge,
                "full_path": full_path,
            },
            "metadata": {"_total": len(list_merge)},
        }

    def _resolve_share_path(
        self,
        share_session,
        share_code: str,
        receive_code: str,
        target_cid: str,
        max_depth: int = 5,
    ) -> List[Dict]:
        """
        在分享目录树中 BFS 查找 target_cid 的完整路径。
        返回格式与 Quark full_path 一致: [{"fid": "...", "file_name": "..."}]
        """
        target_cid = str(target_cid)
        # queue 每项: (当前目录cid, 已累计的路径列表)
        queue = [("", [])]

        for _ in range(max_depth):
            next_queue = []
            for current_cid, current_path in queue:
                offset = 0
                seen_pages = set()
                while True:
                    url = (
                        f"{self.WEB_URL}/webapi/share/snap"
                        f"?share_code={share_code}&offset={offset}&limit={self.PAGE_SIZE}"
                        f"&asc=0&cid={current_cid}"
                        f"&receive_code={receive_code}&format=json"
                    )
                    try:
                        resp = self._request(share_session, "GET", url, timeout=15)
                        data = self._safe_json(resp)
                        if not data.get("state"):
                            break
                        file_list = data.get("data", {}).get("list", [])
                        if not file_list:
                            break
                        offset = self._next_offset(data['data'], file_list, offset, seen_pages)
                        for item in file_list:
                            is_dir = "fid" not in item
                            if not is_dir:
                                continue
                            item_cid = str(item.get("cid", ""))
                            item_name = item.get("n", "")
                            new_path = current_path + [
                                {"fid": item_cid, "file_name": item_name}
                            ]
                            if item_cid == target_cid:
                                return new_path
                            next_queue.append((item_cid, new_path))
                        if offset is None:
                            break
                    except Exception:
                        break
            if not next_queue:
                break
            queue = next_queue

        logger.warning(
            f"[115] _resolve_share_path: 未找到 cid={target_cid}，"
            f"深度限制={max_depth}"
        )
        return []

    def _convert_share_item(self, item: Dict) -> Dict:
        """
        将 115 分享文件项转换为统一格式。
        115 share/snap API 数据结构：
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
            "size": item.get("s", 0),
            "updated_at": int(item.get("t", 0))*1000,
            "share_fid_token": own_id,
            "obj_category": self._get_category(item.get("ico", "")),
        }
