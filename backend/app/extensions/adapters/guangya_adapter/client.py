"""Guangya HTTP client for accounts, storage and public shares."""
from __future__ import annotations

import time
from hashlib import md5
from secrets import token_hex
from typing import Any

import requests

from .responses import _clean_text


def generate_did() -> str:
    return md5(token_hex(16).encode("utf-8")).hexdigest()


def generate_traceparent() -> str:
    return f"00-{token_hex(16)}-{token_hex(8)}-01"


class GuangyaClientLite:
    API_USERRES = "https://api.guangyapan.com/nd.bizuserres.s/v1"
    API_USERRES_V2 = "https://api.guangyapan.com/userres/v1"
    API_CLOUD = "https://api.guangyapan.com/nd.bizcloudcollection.s/v1"
    API_ASSETS = "https://api.guangyapan.com/assets/v1"
    API_ACCOUNT = "https://account.guangyapan.com/v1"
    WEB_ORIGIN = "https://www.guangyapan.com"
    USER_AGENT = (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/147.0.0.0 Safari/537.36"
    )
    CLIENT_ID = "aMe-8VSlkrbQXpUR"

    def __init__(
        self,
        *,
        access_token: str = "",
        refresh_token: str = "",
        device_id: str = "",
    ):
        self.token = _clean_text(access_token)
        self.refresh_token_value = _clean_text(refresh_token)
        self.token_expires_at: float | None = None
        self.device_id = _clean_text(device_id) or generate_did()
        self._session = requests.Session()
        self._session.headers.update(
            {
                "accept": "application/json, text/plain, */*",
                "content-type": "application/json",
                "did": self.device_id,
                "dt": "4",
                "origin": self.WEB_ORIGIN,
                "referer": f"{self.WEB_ORIGIN}/",
                "user-agent": self.USER_AGENT,
            }
        )
        self._update_auth_header()

    def _update_auth_header(self) -> None:
        if self.token:
            self._session.headers["authorization"] = f"Bearer {self.token}"
        else:
            self._session.headers.pop("authorization", None)

    def _account_headers(self, *, with_auth: bool = False) -> dict[str, str]:
        headers = {
            "accept": "*/*",
            "content-type": "application/json",
            "origin": self.WEB_ORIGIN,
            "referer": f"{self.WEB_ORIGIN}/",
            "user-agent": self.USER_AGENT,
            "x-client-id": self.CLIENT_ID,
            "x-client-version": "0.0.1",
            "x-device-id": self.device_id,
            "x-device-model": "chrome%2F147.0.0.0",
            "x-device-name": "PC-Chrome",
            "x-device-sign": f"wdi10.{self.device_id}{token_hex(16)}",
            "x-net-work-type": "NONE",
            "x-os-version": "MacIntel",
            "x-platform-version": "1",
            "x-protocol-version": "301",
            "x-provider-name": "NONE",
            "x-sdk-version": "9.0.2",
        }
        if with_auth and self.token:
            headers["authorization"] = f"Bearer {self.token}"
        return headers

    def _request(
        self,
        method: str,
        url: str,
        *,
        headers: dict[str, str] | None = None,
        retry_on_401: bool = True,
        timeout: int | float = 20,
        **kwargs,
    ) -> requests.Response:
        if self.refresh_token_value and self.token_expires_at and time.time() >= self.token_expires_at:
            self.refresh_token()
        merged_headers = {"traceparent": generate_traceparent()}
        if headers:
            merged_headers.update(headers)
        response = self._session.request(method=method, url=url, headers=merged_headers, timeout=timeout, **kwargs)
        if response.status_code == 401 and retry_on_401 and self.refresh_token_value:
            self.refresh_token()
            merged_headers["traceparent"] = generate_traceparent()
            response = self._session.request(method=method, url=url, headers=merged_headers, timeout=timeout, **kwargs)
        response.raise_for_status()
        return response

    def _request_json(self, method: str, url: str, **kwargs) -> dict[str, Any]:
        response = self._request(method, url, **kwargs)
        try:
            payload = response.json()
        except ValueError as exc:
            raise RuntimeError((response.text or "").strip()[:240] or "响应解析失败") from exc
        if not isinstance(payload, dict):
            raise RuntimeError("响应格式异常")
        return payload

    def login_sms_init(self, phone_number: str, captcha_token: str | None = None) -> dict[str, Any]:
        body: dict[str, Any] = {
            "client_id": self.CLIENT_ID,
            "action": "POST:/v1/auth/verification",
            "device_id": self.device_id,
            "meta": {"phone_number": phone_number},
        }
        if captcha_token:
            body["captcha_token"] = captcha_token
        response = requests.post(
            f"{self.API_ACCOUNT}/shield/captcha/init",
            headers=self._account_headers(),
            json=body,
            timeout=20,
        )
        response.raise_for_status()
        return response.json()

    def login_sms_send(self, phone_number: str, captcha_token: str, target: str = "ANY") -> dict[str, Any]:
        headers = self._account_headers()
        headers["x-captcha-token"] = captcha_token
        response = requests.post(
            f"{self.API_ACCOUNT}/auth/verification",
            headers=headers,
            json={"phone_number": phone_number, "target": target, "client_id": self.CLIENT_ID},
            timeout=20,
        )
        response.raise_for_status()
        return response.json()

    def login_sms_verify(self, verification_id: str, verification_code: str) -> dict[str, Any]:
        response = requests.post(
            f"{self.API_ACCOUNT}/auth/verification/verify",
            headers=self._account_headers(),
            json={
                "verification_id": verification_id,
                "verification_code": verification_code,
                "client_id": self.CLIENT_ID,
            },
            timeout=20,
        )
        response.raise_for_status()
        return response.json()

    def login_sms_signin(
        self,
        verification_code: str,
        verification_token: str,
        username: str,
        captcha_token: str,
    ) -> dict[str, Any]:
        headers = self._account_headers()
        headers["x-captcha-token"] = captcha_token
        response = requests.post(
            f"{self.API_ACCOUNT}/auth/signin",
            headers=headers,
            json={
                "verification_code": verification_code,
                "verification_token": verification_token,
                "username": username,
                "client_id": self.CLIENT_ID,
            },
            timeout=20,
        )
        response.raise_for_status()
        payload = response.json()
        access_token = _clean_text(payload.get("access_token"))
        if access_token:
            self.token = access_token
            self._update_auth_header()
            expires_in = payload.get("expires_in")
            self.token_expires_at = time.time() + float(expires_in) if expires_in else None
            self.refresh_token_value = _clean_text(payload.get("refresh_token") or self.refresh_token_value)
        return payload

    def refresh_token(self, refresh_token: str | None = None) -> dict[str, Any]:
        token = _clean_text(refresh_token or self.refresh_token_value)
        if not token:
            raise RuntimeError("无可用的 refresh_token")
        headers = self._account_headers()
        headers["x-action"] = "401"
        response = requests.post(
            f"{self.API_ACCOUNT}/auth/token",
            headers=headers,
            json={
                "client_id": self.CLIENT_ID,
                "grant_type": "refresh_token",
                "refresh_token": token,
            },
            timeout=20,
        )
        response.raise_for_status()
        payload = response.json()
        access_token = _clean_text(payload.get("access_token"))
        if access_token:
            self.token = access_token
            self._update_auth_header()
            expires_in = payload.get("expires_in")
            self.token_expires_at = time.time() + float(expires_in) if expires_in else None
            self.refresh_token_value = _clean_text(payload.get("refresh_token") or token)
        return payload

    def user_info(self) -> dict[str, Any]:
        response = requests.post(
            f"{self.API_ACCOUNT}/user/me",
            headers=self._account_headers(with_auth=True),
            timeout=20,
        )
        response.raise_for_status()
        return response.json()

    def fs_files(
        self,
        parent_id: str | int | None = None,
        *,
        page: int = 0,
        page_size: int = 50,
        order_by: int = 0,
        sort_type: int = 0,
    ) -> dict[str, Any]:
        data: dict[str, Any] = {
            "parentId": "" if parent_id in (None, "", "0", "/", "root") else parent_id,
            "page": page,
            "pageSize": page_size,
            "orderBy": order_by,
            "sortType": sort_type,
        }
        return self._request_json("POST", f"{self.API_USERRES_V2}/file/get_file_list", json=data)

    def fs_create_dir(self, dir_name: str, parent_id: str | int | None = None) -> dict[str, Any]:
        data = {"dirName": dir_name, "parentId": "" if parent_id in (None, "", "0", "/", "root") else parent_id}
        return self._request_json("POST", f"{self.API_USERRES}/file/create_dir", json=data)

    def fs_rename(self, file_id: str, new_name: str) -> dict[str, Any]:
        return self._request_json(
            "POST",
            f"{self.API_USERRES}/file/rename",
            json={"fileId": file_id, "newName": new_name},
        )

    def fs_delete(self, file_ids: list[str]) -> dict[str, Any]:
        return self._request_json("POST", f"{self.API_USERRES}/file/delete_file", json={"fileIds": file_ids})

    def fs_detail(self, file_id: str) -> dict[str, Any]:
        return self._request_json("POST", f"{self.API_USERRES}/file/get_file_detail", json={"fileId": file_id})

    def get_task_status(self, task_id: str) -> dict[str, Any]:
        return self._request_json("POST", f"{self.API_USERRES}/get_task_status", json={"taskId": task_id})

    def get_assets(self) -> dict[str, Any]:
        return self._request_json("POST", f"{self.API_ASSETS}/get_assets", json={})

    def share_restore(self, access_token: str, file_ids: list[str], parent_id: str | None = "") -> dict[str, Any]:
        return self._request_json(
            "POST",
            f"{self.API_USERRES}/restore_share",
            json={"accessToken": access_token, "fileIds": file_ids, "parentId": parent_id or ""},
        )

    @staticmethod
    def _public_headers() -> dict[str, str]:
        return {
            "accept": "application/json, text/plain, */*",
            "content-type": "application/json",
            "did": generate_did(),
            "dt": "4",
            "origin": GuangyaClientLite.WEB_ORIGIN,
            "referer": f"{GuangyaClientLite.WEB_ORIGIN}/",
            "traceparent": generate_traceparent(),
            "user-agent": GuangyaClientLite.USER_AGENT,
        }

    @staticmethod
    def _public_post(url: str, payload: dict[str, Any]) -> dict[str, Any]:
        response = requests.post(url, headers=GuangyaClientLite._public_headers(), json=payload, timeout=20)
        response.raise_for_status()
        body = response.json()
        if not isinstance(body, dict):
            raise RuntimeError("响应格式异常")
        return body

    @classmethod
    def share_summary(cls, share_id: str) -> dict[str, Any]:
        return cls._public_post(f"{cls.API_USERRES}/get_share_summary", {"shareId": share_id})

    @classmethod
    def share_access_token(cls, share_id: str, code: str) -> dict[str, Any]:
        return cls._public_post(f"{cls.API_USERRES}/get_share_access_token", {"shareId": share_id, "code": code})

    @classmethod
    def share_files_list(
        cls,
        access_token: str,
        *,
        parent_id: str = "",
        page: int = 1,
        page_size: int = 50,
        order_by: int = 0,
        sort_type: int = 0,
    ) -> dict[str, Any]:
        return cls._public_post(
            f"{cls.API_USERRES}/get_share_page_files_list",
            {
                "accessToken": access_token,
                "parentId": parent_id,
                "page": page,
                "pageSize": page_size,
                "orderBy": order_by,
                "sortType": sort_type,
            },
        )
