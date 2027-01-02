"""Public TMDB artwork only; never forward API or browser credentials."""

import re
from typing import Literal

import requests
from fastapi import Response

from app.services.proxy_image_cache import cached_thumbnail_response


ImageKind = Literal["poster", "backdrop"]
_SIZES = {"poster": "w185", "backdrop": "w300"}
_IMAGE_PATH = re.compile(r"/[a-zA-Z0-9_-]{1,128}\.(?:jpg|jpeg|png|webp)")
_MAX_BYTES = 2 * 1024 * 1024


def tmdb_image_path(path: object) -> str | None:
    return path if isinstance(path, str) and _IMAGE_PATH.fullmatch(path) else None


def _fetch_thumbnail(url: str) -> tuple[bytes, str]:
    with requests.Session() as session:
        session.trust_env = False
        with session.get(url, stream=True, allow_redirects=False, timeout=(3, 8)) as upstream:
            if upstream.status_code != 200:
                raise requests.HTTPError(response=upstream)
            content_type = upstream.headers.get("Content-Type", "").split(";", 1)[0].strip().lower()
            if content_type not in {"image/jpeg", "image/png", "image/webp"}:
                raise ValueError("Unexpected TMDB response type")
            size = int(upstream.headers.get("Content-Length") or 0)
            if size < 0 or size > _MAX_BYTES:
                raise ValueError("Invalid TMDB thumbnail size")
            data = bytearray()
            for chunk in upstream.iter_content(chunk_size=16384):
                if len(data) + len(chunk) > _MAX_BYTES:
                    raise ValueError("TMDB thumbnail too large")
                data.extend(chunk)
            return bytes(data), content_type


def thumbnail_response(path: str, kind: ImageKind, if_none_match: str | None) -> Response:
    if not tmdb_image_path(path) or kind not in _SIZES:
        return Response(status_code=400)
    url = f"https://image.tmdb.org/t/p/{_SIZES[kind]}{path}"
    try:
        response = cached_thumbnail_response(
            url=url, if_none_match=if_none_match, fetch=_fetch_thumbnail, max_bytes=_MAX_BYTES,
        )
    except requests.Timeout:
        return Response(status_code=504)
    except requests.HTTPError as exc:
        return Response(status_code=404 if exc.response is not None and exc.response.status_code == 404 else 502)
    except (requests.RequestException, ValueError):
        return Response(status_code=502)
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response
