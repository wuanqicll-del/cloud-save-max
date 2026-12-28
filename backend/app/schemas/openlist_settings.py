from __future__ import annotations

from pydantic import BaseModel, Field, StrictBool, field_validator


class AggregateDefaults(BaseModel):
    quark: str = ""
    drive115: str = ""
    transit: str = ""
    library_source: str = ""
    library_target: str = ""
    delete_download: StrictBool = False
    delete_upload: StrictBool = False
    delete_library: StrictBool = False

    @field_validator("quark", "drive115", "transit", "library_source", "library_target")
    @classmethod
    def normalize_directory(cls, value: str) -> str:
        path = value.strip().replace("\\", "/")
        if not path:
            return ""
        parts = [part for part in path.split("/") if part]
        if any(part in {".", ".."} for part in parts) or "\x00" in path:
            raise ValueError("OpenList 目录不能包含 .、.. 路径段或空字符")
        return "/" + "/".join(parts)


class OpenListConfigOut(BaseModel):
    url: str | None = None
    has_token: bool = False
    aggregate_defaults: AggregateDefaults = Field(default_factory=AggregateDefaults)


class OpenListConfigUpdateIn(BaseModel):
    url: str | None = Field(default=None)
    token: str | None = Field(default=None)
    aggregate_defaults: AggregateDefaults | None = None
