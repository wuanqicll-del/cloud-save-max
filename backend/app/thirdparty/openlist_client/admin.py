from __future__ import annotations

from typing import Any, Mapping

from .transport import OpenListTransport


class ManagementAPI(OpenListTransport):
    def admin_storage_list(self) -> dict[str, Any]:
        return self.request_json("GET", "/api/admin/storage/list")

    def admin_storage_get(self, storage_id: str | int) -> dict[str, Any]:
        return self.request_json("GET", "/api/admin/storage/get", params={"id": str(storage_id)})

    def admin_storage_create(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        return self.request_json("POST", "/api/admin/storage/create", json=dict(payload))

    def admin_storage_update(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        return self.request_json("POST", "/api/admin/storage/update", json=dict(payload))

    def admin_storage_delete(self, storage_id: str | int) -> dict[str, Any]:
        return self.request_json("POST", "/api/admin/storage/delete", json={"id": int(storage_id)})

    def admin_storage_enable(self, storage_id: str | int) -> dict[str, Any]:
        return self.request_json("POST", "/api/admin/storage/enable", json={"id": int(storage_id)})

    def admin_storage_disable(self, storage_id: str | int) -> dict[str, Any]:
        return self.request_json("POST", "/api/admin/storage/disable", json={"id": int(storage_id)})

    def admin_storage_load_all(self) -> dict[str, Any]:
        return self.request_json("POST", "/api/admin/storage/load_all", json={})

    def admin_driver_list(self) -> dict[str, Any]:
        return self.request_json("GET", "/api/admin/driver/list")

    def admin_driver_names(self) -> dict[str, Any]:
        return self.request_json("GET", "/api/admin/driver/names")

    def admin_driver_info(self, driver_name: str) -> dict[str, Any]:
        return self.request_json("GET", "/api/admin/driver/info", params={"name": driver_name})

    def admin_setting_get(self) -> dict[str, Any]:
        return self.request_json("GET", "/api/admin/setting/get")

    def admin_setting_list(self) -> dict[str, Any]:
        return self.request_json("GET", "/api/admin/setting/list")

    def admin_setting_save(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        return self.request_json("POST", "/api/admin/setting/save", json=dict(payload))

    def admin_setting_delete(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        return self.request_json("POST", "/api/admin/setting/delete", json=dict(payload))

    def admin_setting_default(self) -> dict[str, Any]:
        return self.request_json("POST", "/api/admin/setting/default", json={})

    def admin_setting_reset_token(self) -> dict[str, Any]:
        return self.request_json("POST", "/api/admin/setting/reset_token", json={})

    def admin_setting_set_aria2(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        return self.request_json("POST", "/api/admin/setting/set_aria2", json=dict(payload))

    def admin_setting_set_qbit(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        return self.request_json("POST", "/api/admin/setting/set_qbit", json=dict(payload))

    def admin_setting_set_transmission(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        return self.request_json("POST", "/api/admin/setting/set_transmission", json=dict(payload))

    def admin_setting_set_115(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        return self.request_json("POST", "/api/admin/setting/set_115", json=dict(payload))

    def admin_setting_set_115_open(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        return self.request_json("POST", "/api/admin/setting/set_115_open", json=dict(payload))

    def admin_setting_set_123_pan(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        return self.request_json("POST", "/api/admin/setting/set_123_pan", json=dict(payload))

    def admin_setting_set_123_open(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        return self.request_json("POST", "/api/admin/setting/set_123_open", json=dict(payload))

    def admin_setting_set_pikpak(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        return self.request_json("POST", "/api/admin/setting/set_pikpak", json=dict(payload))

    def admin_setting_set_thunder(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        return self.request_json("POST", "/api/admin/setting/set_thunder", json=dict(payload))

    def admin_setting_set_thunderx(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        return self.request_json("POST", "/api/admin/setting/set_thunderx", json=dict(payload))

    def admin_setting_set_thunder_browser(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        return self.request_json("POST", "/api/admin/setting/set_thunder_browser", json=dict(payload))

    def admin_meta_list(self) -> dict[str, Any]:
        return self.request_json("GET", "/api/admin/meta/list")

    def admin_meta_get(self, meta_id: str | int) -> dict[str, Any]:
        return self.request_json("GET", "/api/admin/meta/get", params={"id": str(meta_id)})

    def admin_meta_create(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        return self.request_json("POST", "/api/admin/meta/create", json=dict(payload))

    def admin_meta_update(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        return self.request_json("POST", "/api/admin/meta/update", json=dict(payload))

    def admin_meta_delete(self, meta_id: str | int) -> dict[str, Any]:
        return self.request_json("POST", "/api/admin/meta/delete", json={"id": int(meta_id)})

    def admin_user_list(self) -> dict[str, Any]:
        return self.request_json("GET", "/api/admin/user/list")

    def admin_user_get(self, user_id: str | int) -> dict[str, Any]:
        return self.request_json("GET", "/api/admin/user/get", params={"id": str(user_id)})

    def admin_user_create(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        return self.request_json("POST", "/api/admin/user/create", json=dict(payload))

    def admin_user_update(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        return self.request_json("POST", "/api/admin/user/update", json=dict(payload))

    def admin_user_cancel_2fa(self, user_id: str | int) -> dict[str, Any]:
        return self.request_json("POST", "/api/admin/user/cancel_2fa", json={"id": int(user_id)})

    def admin_user_delete(self, user_id: str | int) -> dict[str, Any]:
        return self.request_json("POST", "/api/admin/user/delete", json={"id": int(user_id)})

    def admin_user_del_cache(self, user_id: str | int) -> dict[str, Any]:
        return self.request_json("POST", "/api/admin/user/del_cache", json={"id": int(user_id)})

    def admin_user_sshkey_list(self) -> dict[str, Any]:
        return self.request_json("GET", "/api/admin/user/sshkey/list")

    def admin_user_sshkey_delete(self, key_id: str | int) -> dict[str, Any]:
        return self.request_json("POST", "/api/admin/user/sshkey/delete", json={"id": int(key_id)})

    def admin_message_get(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        return self.request_json("POST", "/api/admin/message/get", json=dict(payload))

    def admin_message_send(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        return self.request_json("POST", "/api/admin/message/send", json=dict(payload))

    def admin_index_build(self, payload: Mapping[str, Any] | None = None) -> dict[str, Any]:
        return self.request_json("POST", "/api/admin/index/build", json=dict(payload or {}))

    def admin_index_update(self, payload: Mapping[str, Any] | None = None) -> dict[str, Any]:
        return self.request_json("POST", "/api/admin/index/update", json=dict(payload or {}))

    def admin_index_stop(self) -> dict[str, Any]:
        return self.request_json("POST", "/api/admin/index/stop", json={})

    def admin_index_clear(self) -> dict[str, Any]:
        return self.request_json("POST", "/api/admin/index/clear", json={})

    def admin_index_progress(self) -> dict[str, Any]:
        return self.request_json("GET", "/api/admin/index/progress")

    def admin_scan_start(self, payload: Mapping[str, Any] | None = None) -> dict[str, Any]:
        return self.request_json("POST", "/api/admin/scan/start", json=dict(payload or {}))

    def admin_scan_stop(self) -> dict[str, Any]:
        return self.request_json("POST", "/api/admin/scan/stop", json={})

    def admin_scan_progress(self) -> dict[str, Any]:
        return self.request_json("GET", "/api/admin/scan/progress")
