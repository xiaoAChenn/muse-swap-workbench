from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

JobStatus = Literal[
    "DRAFT",
    "IMPORTING",
    "SCANNING_CAST",
    "WAITING_CAST_PICK",
    "QUEUED",
    "PACKAGING",
    "PACKAGED",
    "UPLOADING_MUSE",
    "SENT_TO_MUSE",
    "RENDERING_PREVIEW",
    "WAITING_PREVIEW_APPROVAL",
    "RENDERING_FULL",
    "POST_PROCESSING",
    "NEEDS_USER_ACTION",
    "COMPLETED",
    "FAILED",
    "CANCELLED",
]


class CastMapping(BaseModel):
    source_id: str | None = None
    source_desc: str = Field(..., min_length=1)
    character_id: str = Field(..., min_length=1)
    scope: Literal["full", "face", "makeup"] = "full"


class JobOptions(BaseModel):
    remove_watermark: bool = True
    trim_douyin_outro: bool = True
    ai_engine: Literal["auto", "agy", "openai_compat", "gemini"] | None = None
    agy_model: str | None = None
    agy_effort: str | None = None
    extra_notes: str = ""


class CharacterUpdate(BaseModel):
    name: str | None = None
    description: str | None = None
    tags: list[str] | None = None
    default_scope: Literal["full", "face", "makeup"] | None = None


class AccountCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=60)
    base_url: str = "https://muse.ai"
    notes: str = ""
    is_default: bool = False


class AccountUpdate(BaseModel):
    name: str | None = None
    base_url: str | None = None
    notes: str | None = None
    is_default: bool | None = None


class JobStartRequest(BaseModel):
    mode: Literal["scan", "direct"] | None = None
    cast_mappings: list[CastMapping] | None = None
    options: JobOptions | None = None
    muse_account_id: str | None = None
    skip_packaging: bool = False


class JobUpdateRequest(BaseModel):
    title: str | None = None
    mode: Literal["scan", "direct"] | None = None
    cast_mappings: list[CastMapping] | None = None
    options: JobOptions | None = None
    muse_account_id: str | None = None
    muse_thread_url: str | None = None


class SettingsUpdate(BaseModel):
    values: dict[str, Any]
    clear_api_key: bool = False


class TestApiRequest(BaseModel):
    provider: Literal["openai_compat", "gemini"] = "openai_compat"
    base_url: str = ""
    api_key: str = ""
    model: str = ""
