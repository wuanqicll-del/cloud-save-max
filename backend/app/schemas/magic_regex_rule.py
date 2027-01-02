from __future__ import annotations

from pydantic import BaseModel, Field


class MagicRegexRuleUpsertIn(BaseModel):
    label: str | None = Field(default=None, max_length=128)
    pattern: str | None = Field(default=None, max_length=2048)
    replace: str | None = Field(default=None, max_length=2048)
    enabled: bool | None = None


class MagicRegexRuleItemOut(BaseModel):
    key: str = Field(min_length=1, max_length=64)
    label: str | None = Field(default=None, max_length=128)
    enabled: bool
    built_in: bool
    overridden: bool
    pattern: str = Field(default="", max_length=2048)
    replace: str = Field(default="", max_length=2048)
    default_pattern: str | None = Field(default=None, max_length=2048)
    default_replace: str | None = Field(default=None, max_length=2048)


class MagicRegexRuleListOut(BaseModel):
    rules: list[MagicRegexRuleItemOut] = []
    variables: dict[str, str] = Field(default_factory=dict)
