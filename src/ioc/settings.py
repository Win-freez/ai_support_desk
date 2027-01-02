import json
import os
from decimal import Decimal
from typing import Self

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class SettingsLLM(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="LLM_",
        populate_by_name=True,
        env_parse_none_str="null",
        frozen=True,
        str_strip_whitespace=True,
    )

    model: str = Field(min_length=1)
    limit_tokens_input: int = Field(
        validation_alias="LLM_MAX_INPUT_TOKENS", default=8192, gt=0
    )
    limit_tokens_output: int = Field(
        validation_alias="LLM_MAX_OUTPUT_TOKENS", default=1024, gt=0
    )
    temperature: float | None = Field(default=0.2, ge=0, le=2)
    top_p: float | None = Field(default=1.0, gt=0, le=1)


class SettingsChats(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="DESK_",
        populate_by_name=True,
        frozen=True,
        hide_input_in_errors=True,
    )
    is_demo: bool = Field(default=True, validation_alias="DESK_DEMO")
    debounce_seconds: float = Field(default=2.0, ge=0)
    timeout_batch_seconds: float = Field(
        validation_alias="DESK_MAX_WAIT_SECONDS", default=10.0, gt=0
    )
    window_context: int = Field(
        validation_alias="DESK_CONTEXT_WINDOW", default=16384, gt=0
    )
    margin_safety: int = Field(validation_alias="DESK_SAFETY_MARGIN", default=512, ge=0)
    threshold_summary: Decimal = Field(
        validation_alias="DESK_SUMMARY_THRESHOLD", default=Decimal("0.70"), gt=0, le=1
    )
    threshold_summary_priority: Decimal = Field(
        validation_alias="DESK_SUMMARY_PRIORITY_THRESHOLD",
        default=Decimal("0.85"),
        gt=0,
        le=1,
    )
    ratio_budget_memory: Decimal = Field(
        validation_alias="DESK_MEMORY_BUDGET_RATIO", default=Decimal("0.33"), gt=0, le=1
    )
    limit_history: int = Field(validation_alias="DESK_HISTORY_LIMIT", default=128, gt=0)
    workers: int = Field(default=2, ge=1, le=32)
    interval_poll_seconds: float = Field(
        validation_alias="DESK_POLL_INTERVAL_SECONDS",
        default=0.5,
        gt=0,
        allow_inf_nan=False,
    )

    @model_validator(mode="after")
    def validate_thresholds_summary(self) -> Self:
        if self.threshold_summary >= self.threshold_summary_priority:
            raise ValueError(
                "DESK_SUMMARY_THRESHOLD must be below DESK_SUMMARY_PRIORITY_THRESHOLD"
            )
        return self

    def get_keys_api(self) -> dict[str, str]:
        value = os.getenv("DESK_API_KEYS")
        if not value and self.is_demo:
            return {"demo": "local-demo"}
        if not value:
            raise ValueError("Set DESK_API_KEYS before enabling a live model")
        keys = json.loads(value)
        if (
            not isinstance(keys, dict)
            or not keys
            or any(
                not name.strip()
                or not isinstance(key, str)
                or not key.strip()
                or (not self.is_demo and len(key) < 32)
                for name, key in keys.items()
            )
            or len(set(keys.values())) != len(keys)
        ):
            raise ValueError(
                "Use unique API keys per user, with at least 32 characters in live mode"
            )
        return keys
