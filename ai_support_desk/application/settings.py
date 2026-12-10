from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class LLMSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="LLM_",
        env_parse_none_str="null",
        frozen=True,
        str_strip_whitespace=True,
    )

    model: str = Field(min_length=1)
    max_input_tokens: int = Field(default=8192, gt=0)
    max_output_tokens: int = Field(default=1024, gt=0)
    temperature: float | None = Field(default=0.2, ge=0, le=2)
    top_p: float | None = Field(default=1.0, gt=0, le=1)
