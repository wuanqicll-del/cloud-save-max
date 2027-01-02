from __future__ import annotations

from typing import Any, Literal, Mapping

from .admin import ManagementAPI
from .files import FileAPI
from .transport import OpenListError


__all__ = ["OpenListClient", "OpenListError"]


class OpenListClient(ManagementAPI, FileAPI):
    def auth_login(self, username: str, password: str) -> dict[str, Any]:
        return self.request_json("POST", "/api/auth/login", json={"username": username, "password": password})

    def auth_login_hash(self, username: str, password: str) -> dict[str, Any]:
        return self.request_json("POST", "/api/auth/login/hash", json={"username": username, "password": password})

    def auth_login_ldap(self, username: str, password: str) -> dict[str, Any]:
        return self.request_json("POST", "/api/auth/login/ldap", json={"username": username, "password": password})

    def me(self) -> dict[str, Any]:
        return self.request_json("GET", "/api/me")

    def me_update(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        return self.request_json("POST", "/api/me/update", json=dict(payload))

    def me_sshkey_list(self) -> dict[str, Any]:
        return self.request_json("GET", "/api/me/sshkey/list")

    def me_sshkey_add(self, title: str, key: str) -> dict[str, Any]:
        return self.request_json("POST", "/api/me/sshkey/add", json={"title": title, "key": key})

    def me_sshkey_delete(self, key_id: int) -> dict[str, Any]:
        return self.request_json("POST", "/api/me/sshkey/delete", json={"id": key_id})

    def auth_2fa_generate(self) -> dict[str, Any]:
        return self.request_json("POST", "/api/auth/2fa/generate", json={})

    def auth_2fa_verify(self, code: str) -> dict[str, Any]:
        return self.request_json("POST", "/api/auth/2fa/verify", json={"code": code})

    def auth_logout(self) -> dict[str, Any]:
        return self.request_json("GET", "/api/auth/logout")

    def auth_sso(self, method: str) -> bytes:
        return self.request("GET", "/api/auth/sso", params={"method": method}, ensure_success=False, allow_retry=False)

    def auth_sso_callback(self, method: str, *, params: Mapping[str, Any] | None = None) -> bytes:
        p = dict(params or {})
        p["method"] = method
        return self.request("GET", "/api/auth/sso_callback", params=p, ensure_success=False, allow_retry=False)

    def authn_webauthn_begin_login(self) -> dict[str, Any]:
        return self.request_json("GET", "/api/authn/webauthn_begin_login")

    def authn_webauthn_finish_login(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        return self.request_json("POST", "/api/authn/webauthn_finish_login", json=dict(payload))

    def authn_webauthn_begin_registration(self) -> dict[str, Any]:
        return self.request_json("GET", "/api/authn/webauthn_begin_registration")

    def authn_webauthn_finish_registration(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        return self.request_json("POST", "/api/authn/webauthn_finish_registration", json=dict(payload))

    def authn_delete_authn(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        return self.request_json("POST", "/api/authn/delete_authn", json=dict(payload))

    def authn_getcredentials(self) -> dict[str, Any]:
        return self.request_json("GET", "/api/authn/getcredentials")

    def public_settings(self) -> dict[str, Any]:
        return self.request_json("GET", "/api/public/settings", ensure_success=False)

    def public_offline_download_tools(self) -> dict[str, Any]:
        return self.request_json("GET", "/api/public/offline_download_tools", ensure_success=False)

    def public_archive_extensions(self) -> dict[str, Any]:
        return self.request_json("GET", "/api/public/archive_extensions", ensure_success=False)

    def task_undone(self, task_type: Literal["upload", "copy", "move", "offline_download", "offline_download_transfer", "decompress", "decompress_upload"]) -> dict[str, Any]:
        return self.request_json("GET", f"/api/task/{task_type}/undone")

    def task_done(self, task_type: Literal["upload", "copy", "move", "offline_download", "offline_download_transfer", "decompress", "decompress_upload"]) -> dict[str, Any]:
        return self.request_json("GET", f"/api/task/{task_type}/done")

    def task_info(self, task_type: str, tid: str) -> dict[str, Any]:
        return self.request_json("POST", f"/api/task/{task_type}/info", params={"tid": tid})

    def task_cancel(self, task_type: str, tid: str) -> dict[str, Any]:
        return self.request_json("POST", f"/api/task/{task_type}/cancel", params={"tid": tid})

    def task_delete(self, task_type: str, tid: str) -> dict[str, Any]:
        return self.request_json("POST", f"/api/task/{task_type}/delete", params={"tid": tid})

    def task_retry(self, task_type: str, tid: str) -> dict[str, Any]:
        return self.request_json("POST", f"/api/task/{task_type}/retry", params={"tid": tid})

    def task_cancel_some(self, task_type: str, tids: list[str]) -> dict[str, Any]:
        return self.request_json("POST", f"/api/task/{task_type}/cancel_some", json=list(tids))

    def task_delete_some(self, task_type: str, tids: list[str]) -> dict[str, Any]:
        return self.request_json("POST", f"/api/task/{task_type}/delete_some", json=list(tids))

    def task_retry_some(self, task_type: str, tids: list[str]) -> dict[str, Any]:
        return self.request_json("POST", f"/api/task/{task_type}/retry_some", json=list(tids))

    def task_clear_done(self, task_type: str) -> dict[str, Any]:
        return self.request_json("POST", f"/api/task/{task_type}/clear_done")

    def task_clear_succeeded(self, task_type: str) -> dict[str, Any]:
        return self.request_json("POST", f"/api/task/{task_type}/clear_succeeded")

    def task_retry_failed(self, task_type: str) -> dict[str, Any]:
        return self.request_json("POST", f"/api/task/{task_type}/retry_failed")

    def admin_task_undone(self, task_type: str) -> dict[str, Any]:
        return self.request_json("GET", f"/api/admin/task/{task_type}/undone")

    def admin_task_done(self, task_type: str) -> dict[str, Any]:
        return self.request_json("GET", f"/api/admin/task/{task_type}/done")

    def admin_task_info(self, task_type: str, tid: str) -> dict[str, Any]:
        return self.request_json("POST", f"/api/admin/task/{task_type}/info", params={"tid": tid})

    def admin_task_cancel(self, task_type: str, tid: str) -> dict[str, Any]:
        return self.request_json("POST", f"/api/admin/task/{task_type}/cancel", params={"tid": tid})

    def admin_task_delete(self, task_type: str, tid: str) -> dict[str, Any]:
        return self.request_json("POST", f"/api/admin/task/{task_type}/delete", params={"tid": tid})

    def admin_task_retry(self, task_type: str, tid: str) -> dict[str, Any]:
        return self.request_json("POST", f"/api/admin/task/{task_type}/retry", params={"tid": tid})

    def admin_task_cancel_some(self, task_type: str, tids: list[str]) -> dict[str, Any]:
        return self.request_json("POST", f"/api/admin/task/{task_type}/cancel_some", json=list(tids))

    def admin_task_delete_some(self, task_type: str, tids: list[str]) -> dict[str, Any]:
        return self.request_json("POST", f"/api/admin/task/{task_type}/delete_some", json=list(tids))

    def admin_task_retry_some(self, task_type: str, tids: list[str]) -> dict[str, Any]:
        return self.request_json("POST", f"/api/admin/task/{task_type}/retry_some", json=list(tids))

    def admin_task_clear_done(self, task_type: str) -> dict[str, Any]:
        return self.request_json("POST", f"/api/admin/task/{task_type}/clear_done")

    def admin_task_clear_succeeded(self, task_type: str) -> dict[str, Any]:
        return self.request_json("POST", f"/api/admin/task/{task_type}/clear_succeeded")

    def admin_task_retry_failed(self, task_type: str) -> dict[str, Any]:
        return self.request_json("POST", f"/api/admin/task/{task_type}/retry_failed")

    def share_list(self) -> dict[str, Any]:
        return self.request_json("POST", "/api/share/list", json={})

    def share_get(self, share_id: str | int) -> dict[str, Any]:
        return self.request_json("GET", "/api/share/get", params={"id": str(share_id)})

    def share_create(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        return self.request_json("POST", "/api/share/create", json=dict(payload))

    def share_update(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        return self.request_json("POST", "/api/share/update", json=dict(payload))

    def share_delete(self, share_id: str | int) -> dict[str, Any]:
        return self.request_json("POST", "/api/share/delete", json={"id": int(share_id)})

    def share_enable(self, share_id: str | int) -> dict[str, Any]:
        return self.request_json("POST", "/api/share/enable", json={"id": int(share_id)})

    def share_disable(self, share_id: str | int) -> dict[str, Any]:
        return self.request_json("POST", "/api/share/disable", json={"id": int(share_id)})
