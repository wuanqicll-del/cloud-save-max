from __future__ import annotations

from pydantic import BaseModel, Field


class SystemSettingOut(BaseModel):
    preferred_sharers: str = Field(default="", description="优选分享者列表，多个昵称用竖线分隔")
    blocked_sharers: str = Field(default="", description="屏蔽分享者列表，多个昵称用竖线分隔")
    validate_batch_size: int = Field(default=5, description="搜索验证并行数")
    preview_cache_ttl_seconds: int = Field(default=300, description="文件列表缓存时长（秒）")
    transfer_preview_cache_minutes: int = Field(default=10, ge=0, description="转存预览缓存时长（分钟），0 关闭")


class SystemSettingUpdateIn(BaseModel):
    preferred_sharers: str | None = Field(default=None, description="优选分享者列表，多个昵称用竖线分隔")
    blocked_sharers: str | None = Field(default=None, description="屏蔽分享者列表，多个昵称用竖线分隔")
    validate_batch_size: int | None = Field(default=None, description="搜索验证并行数")
    preview_cache_ttl_seconds: int | None = Field(default=None, description="文件列表缓存时长（秒）")
    transfer_preview_cache_minutes: int | None = Field(default=None, ge=0, description="转存预览缓存时长（分钟），0 关闭")


class FilterWordRule(BaseModel):
    name: str = Field(min_length=1, max_length=64)
    keywords: str = Field(default="", max_length=1024)


class FilterWordRuleListOut(BaseModel):
    rules: list[FilterWordRule] = []
