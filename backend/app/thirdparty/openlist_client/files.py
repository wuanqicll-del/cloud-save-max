from __future__ import annotations

from pathlib import Path
from typing import Any, BinaryIO, Callable, Iterable, Mapping

from .transport import OpenListTransport, OpenListError


class FileAPI(OpenListTransport):
    def fs_list(
        self,
        path: str,
        *,
        password: str = "",
        refresh: bool = False,
        page: int = 1,
        per_page: int = 30,
    ) -> dict[str, Any]:
        payload = {
            "path": path,
            "password": password,
            "refresh": bool(refresh),
            "page": int(page),
            "per_page": int(per_page),
        }
        try:
            return self.request_json("POST", "/api/fs/listGet", json=payload)
        except Exception:
            return self.request_json("POST", "/api/fs/list", json=payload)

    def fs_get(self, path: str, *, password: str = "") -> dict[str, Any]:
        return self.request_json("POST", "/api/fs/get", json={"path": path, "password": password})

    def download_url(
        self,
        url: str,
        *,
        dst_path: str | Path | None = None,
        fileobj: BinaryIO | None = None,
        on_chunk: Callable[[int], None] | None = None,
        chunk_size: int = 1024 * 1024,
        timeout_seconds: float | None = None,
    ) -> int:
        if (dst_path is None) == (fileobj is None):
            raise ValueError("Either dst_path or fileobj must be provided")
        timeout = float(timeout_seconds) if timeout_seconds is not None else self.timeout_seconds
        resp = self.session.get(str(url), stream=True, timeout=timeout, verify=self.verify)
        resp.raise_for_status()
        written = 0
        if dst_path is not None:
            p = Path(dst_path)
            p.parent.mkdir(parents=True, exist_ok=True)
            with p.open("wb") as f:
                for chunk in resp.iter_content(chunk_size=chunk_size):
                    if not chunk:
                        continue
                    f.write(chunk)
                    written += len(chunk)
                    if on_chunk:
                        on_chunk(len(chunk))
        else:
            assert fileobj is not None
            for chunk in resp.iter_content(chunk_size=chunk_size):
                if not chunk:
                    continue
                fileobj.write(chunk)
                written += len(chunk)
                if on_chunk:
                    on_chunk(len(chunk))
        return written

    def download_by_path(
        self,
        path: str,
        *,
        password: str = "",
        dst_path: str | Path | None = None,
        fileobj: BinaryIO | None = None,
        on_chunk: Callable[[int], None] | None = None,
        chunk_size: int = 1024 * 1024,
        timeout_seconds: float | None = None,
    ) -> int:
        resp = self.fs_get(path, password=password)
        data = resp.get("data") if isinstance(resp, dict) else None
        raw_url = ""
        if isinstance(data, dict):
            raw_url = str(data.get("raw_url") or data.get("rawURL") or data.get("rawUrl") or "").strip()
        if not raw_url:
            raise OpenListError("OpenList fs_get missing raw_url", payload=resp)
        return self.download_url(
            raw_url,
            dst_path=dst_path,
            fileobj=fileobj,
            on_chunk=on_chunk,
            chunk_size=chunk_size,
            timeout_seconds=timeout_seconds,
        )

    def fs_dirs(self, path: str, *, password: str = "", force_root: bool = False) -> dict[str, Any]:
        return self.request_json(
            "POST",
            "/api/fs/dirs",
            json={"path": path, "password": password, "force_root": bool(force_root)},
        )

    def fs_search(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        return self.request_json("POST", "/api/fs/search", json=dict(payload))

    def fs_other(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        return self.request_json("POST", "/api/fs/other", json=dict(payload))

    def fs_mkdir(self, path: str) -> dict[str, Any]:
        return self.request_json("POST", "/api/fs/mkdir", json={"path": path})

    def fs_rename(self, path: str, name: str, *, overwrite: bool = False) -> dict[str, Any]:
        return self.request_json("POST", "/api/fs/rename", json={"path": path, "name": name, "overwrite": bool(overwrite)})

    def fs_batch_rename(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        return self.request_json("POST", "/api/fs/batch_rename", json=dict(payload))

    def fs_regex_rename(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        return self.request_json("POST", "/api/fs/regex_rename", json=dict(payload))

    def fs_move(
        self,
        src_dir: str,
        dst_dir: str,
        names: Iterable[str],
        *,
        overwrite: bool = False,
        skip_existing: bool = False,
    ) -> dict[str, Any]:
        return self.request_json(
            "POST",
            "/api/fs/move",
            json={
                "src_dir": src_dir,
                "dst_dir": dst_dir,
                "names": list(names),
                "overwrite": bool(overwrite),
                "skip_existing": bool(skip_existing),
            },
        )

    def fs_recursive_move(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        return self.request_json("POST", "/api/fs/recursive_move", json=dict(payload))

    def fs_copy(
        self,
        src_dir: str,
        dst_dir: str,
        names: Iterable[str],
        *,
        overwrite: bool = False,
        skip_existing: bool = False,
        merge: bool = False,
    ) -> dict[str, Any]:
        return self.request_json(
            "POST",
            "/api/fs/copy",
            json={
                "src_dir": src_dir,
                "dst_dir": dst_dir,
                "names": list(names),
                "overwrite": bool(overwrite),
                "skip_existing": bool(skip_existing),
                "merge": bool(merge),
            },
            allow_retry=False,
        )

    def fs_remove(self, dir_path: str, names: Iterable[str], *, allow_retry: bool = True) -> dict[str, Any]:
        return self.request_json("POST", "/api/fs/remove", json={"dir": dir_path, "names": list(names)},
                                 allow_retry=allow_retry)

    def fs_remove_empty_directory(self, src_dir: str) -> dict[str, Any]:
        return self.request_json("POST", "/api/fs/remove_empty_directory", json={"src_dir": src_dir})

    def fs_archive_decompress(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        return self.request_json("POST", "/api/fs/archive/decompress", json=dict(payload))

    def fs_archive_meta(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        return self.request_json("POST", "/api/fs/archive/meta", json=dict(payload))

    def fs_archive_list(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        return self.request_json("POST", "/api/fs/archive/list", json=dict(payload))

    def fs_get_direct_upload_info(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        return self.request_json("POST", "/api/fs/get_direct_upload_info", json=dict(payload))

    def fs_link(self, path: str) -> dict[str, Any]:
        return self.request_json("POST", "/api/fs/link", json={"path": path})

    def fs_put(
        self,
        file_path: str,
        content: bytes | BinaryIO,
        *,
        password: str = "",
        md5: str | None = None,
        sha1: str | None = None,
        sha256: str | None = None,
        content_length: int | None = None,
    ) -> dict[str, Any]:
        h: dict[str, str] = {"File-Path": self._latin1_transport(file_path)}
        if password:
            h["Password"] = password
        if md5:
            h["X-File-Md5"] = md5
        if sha1:
            h["X-File-Sha1"] = sha1
        if sha256:
            h["X-File-Sha256"] = sha256
        if content_length is not None:
            h["Content-Length"] = str(int(content_length))

        url = self._url("/api/fs/put")
        resp = self.session.request(
            method="PUT",
            url=url,
            data=content,
            headers=self._headers(h),
            timeout=self.timeout_seconds,
            verify=self.verify,
        )
        if resp.status_code >= 400:
            raise OpenListError("OpenList fs_put failed", http_status=resp.status_code, payload=resp.text[:500])
        payload = resp.json()
        self._ensure_api_success(payload, http_status=resp.status_code)
        return payload

    def fs_form(
        self,
        file_path: str,
        files: Mapping[str, Any],
        *,
        password: str = "",
        data: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]:
        h: dict[str, str] = {"File-Path": self._latin1_transport(file_path)}
        if password:
            h["Password"] = password
        url = self._url("/api/fs/form")
        resp = self.session.request(
            method="PUT",
            url=url,
            data=dict(data or {}),
            files=dict(files),
            headers=self._headers(h),
            timeout=self.timeout_seconds,
            verify=self.verify,
        )
        if resp.status_code >= 400:
            raise OpenListError("OpenList fs_form failed", http_status=resp.status_code, payload=resp.text[:500])
        payload = resp.json()
        self._ensure_api_success(payload, http_status=resp.status_code)
        return payload

    def fs_add_offline_download(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        return self.request_json("POST", "/api/fs/add_offline_download", json=dict(payload))
