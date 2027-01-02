from __future__ import annotations

import random
import time
from dataclasses import dataclass
from typing import Any, Mapping
import logging

import requests


logger = logging.getLogger(__name__)


@dataclass(slots=True)
class OpenListError(Exception):
    message: str
    http_status: int | None = None
    api_code: int | str | None = None
    api_message: str | None = None
    payload: Any | None = None

    def __str__(self) -> str:
        parts: list[str] = []
        if self.http_status is not None:
            parts.append(f"http_status={self.http_status}")
        if self.api_code is not None:
            parts.append(f"api_code={self.api_code}")
        if self.api_message:
            parts.append(f"api_message={self.api_message}")
        parts.append(self.message)
        return " | ".join(parts)


class OpenListTransport:
    def __init__(
        self,
        base_url: str,
        *,
        token: str | None = None,
        timeout_seconds: float = 10.0,
        max_retries: int = 3,
        backoff_seconds: float = 0.5,
        verify: bool = True,
        session: requests.Session | None = None,
    ):
        self.base_url = str(base_url or "").rstrip("/")
        self.token = (token or "").strip()
        self.timeout_seconds = float(timeout_seconds)
        self.max_retries = int(max_retries)
        self.backoff_seconds = float(backoff_seconds)
        self.verify = bool(verify)

        self.session = session or requests.Session()

    def set_token(self, token: str | None) -> None:
        self.token = (token or "").strip()

    def _url(self, endpoint: str) -> str:
        endpoint = "/" + str(endpoint or "").lstrip("/")
        return f"{self.base_url}{endpoint}"

    def _headers(self, extra: Mapping[str, str] | None = None) -> dict[str, str]:
        headers: dict[str, str] = {}
        if self.token:
            headers["Authorization"] = self.token
        if extra:
            headers.update({str(k): str(v) for k, v in extra.items()})
        return headers

    @staticmethod
    def _latin1_transport(value: str) -> str:
        text = str(value or "")
        try:
            text.encode("latin-1")
            return text
        except Exception:
            return text.encode("utf-8").decode("latin-1")

    def _sleep(self, attempt: int) -> None:
        sleep_s = self.backoff_seconds * (2**attempt)
        sleep_s = sleep_s + random.random() * max(0.0, sleep_s / 5)
        time.sleep(sleep_s)

    def request(
        self,
        method: str,
        endpoint: str,
        *,
        params: Mapping[str, Any] | None = None,
        json: Any | None = None,
        data: Any | None = None,
        headers: Mapping[str, str] | None = None,
        timeout_seconds: float | None = None,
        allow_retry: bool = True,
        ensure_success: bool = False,
    ) -> Any:
        url = self._url(endpoint)
        last_exc: Exception | None = None
        retries = self.max_retries if allow_retry else 0
        timeout = float(timeout_seconds) if timeout_seconds is not None else self.timeout_seconds

        for attempt in range(retries + 1):
            try:
                resp = self.session.request(
                    method=str(method or "GET").upper(),
                    url=url,
                    params=dict(params) if params else None,
                    json=json,
                    data=data,
                    headers=self._headers(headers),
                    timeout=timeout,
                    verify=self.verify,
                )
                if resp.status_code in (429, 500, 502, 503, 504):
                    raise requests.exceptions.HTTPError(f"status={resp.status_code}", response=resp)
                resp.raise_for_status()

                content_type = resp.headers.get("Content-Type", "")
                if "application/json" in content_type or resp.text.startswith("{") or resp.text.startswith("["):
                    payload = resp.json()
                    if ensure_success:
                        self._ensure_api_success(payload, http_status=resp.status_code)
                    return payload
                return resp.content
            except Exception as e:
                last_exc = e
                if attempt >= retries:
                    break
                self._sleep(attempt)

        if isinstance(last_exc, requests.exceptions.HTTPError) and getattr(last_exc, "response", None) is not None:
            r = last_exc.response
            raise OpenListError(
                "OpenList request failed",
                http_status=getattr(r, "status_code", None),
                payload=(r.text[:500] if getattr(r, "text", None) else None),
            ) from last_exc
        raise OpenListError("OpenList request failed") from last_exc

    def request_json(
        self,
        method: str,
        endpoint: str,
        *,
        params: Mapping[str, Any] | None = None,
        json: Any | None = None,
        headers: Mapping[str, str] | None = None,
        timeout_seconds: float | None = None,
        allow_retry: bool = True,
        ensure_success: bool = True,
    ) -> dict[str, Any]:
        payload = self.request(
            method,
            endpoint,
            params=params,
            json=json,
            headers=headers,
            timeout_seconds=timeout_seconds,
            allow_retry=allow_retry,
            ensure_success=False,
        )
        if not isinstance(payload, dict):
            raise OpenListError("OpenList JSON response is not an object", payload=payload)
        if ensure_success:
            self._ensure_api_success(payload)
        return payload

    def _ensure_api_success(self, payload: Any, *, http_status: int | None = None) -> None:
        if not isinstance(payload, dict):
            raise OpenListError("OpenList API payload is not a JSON object", http_status=http_status, payload=payload)
        if "code" not in payload:
            return
        code = payload.get("code")
        if str(code) == "200":
            return
        logger.error(f"OpenList API returned non-success code: {code} with message: {payload.get('message') or ''}")
        raise OpenListError(
            "OpenList API returned non-success code",
            http_status=http_status,
            api_code=code,
            api_message=str(payload.get("message") or ""),
            payload=payload,
        )

    def ping(self) -> bool:
        try:
            raw = self.request("GET", "/ping", allow_retry=False, ensure_success=False)
            if isinstance(raw, (bytes, bytearray)):
                return raw.strip() == b"pong"
            return str(raw).strip() == "pong"
        except Exception:
            return False
