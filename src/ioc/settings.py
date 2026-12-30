from pydantic import Field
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
