from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field


class TemplateDefaultIn(BaseModel):
    category: Literal["电视剧", "综艺"]
    template_id: int | None = Field(gt=0)


class TemplateIn(BaseModel):
    name: str = Field(min_length=1, max_length=128)
    config: dict[str, Any] = Field(default_factory=dict)


class TemplateUpdateIn(BaseModel):
    name: str | None = Field(default=None, max_length=128)
    config: dict[str, Any] | None = None


class TemplateOut(BaseModel):
    id: int
    name: str
    config: dict[str, Any]
    created_at: str | None = None
    updated_at: str | None = None
