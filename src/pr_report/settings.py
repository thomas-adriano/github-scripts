from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Annotated, Any

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict


def split_csv(value: Any) -> list[str] | Any:
    """Split a comma-separated string into a stripped, non-empty list.

    Pass-through for non-string inputs (so pydantic still sees lists as lists).
    """
    if value is None or value == "":
        return []
    if isinstance(value, str):
        return [part.strip() for part in value.split(",") if part.strip()]
    return value


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    github_token: SecretStr
    start_date: date | None = None
    end_date: date | None = None
    authors: Annotated[list[str], NoDecode] = Field(default_factory=list)
    orgs: Annotated[list[str], NoDecode] = Field(default_factory=list)
    repos: Annotated[list[str], NoDecode] = Field(default_factory=list)
    output_dir: Path = Path("./output")
    open_only: bool = False
    not_approved: bool = False

    @field_validator("authors", "orgs", "repos", mode="before")
    @classmethod
    def _parse_list(cls, value: Any) -> list[str] | Any:
        return split_csv(value)


def resolve_settings(base: Settings, cli_overrides: dict[str, Any]) -> Settings:
    """Apply CLI overrides on top of env-loaded settings and validate the result.

    CLI overrides win when they carry a meaningful value (not None and, for lists,
    not empty). The merged settings are then validated:
      * not_approved is only valid together with open_only
      * at least one of orgs/repos must be provided (search scope is required)
      * unless open_only is set:
          - start_date must be set
          - end_date defaults to today() if unset
          - end_date must be >= start_date
    """
    effective: dict[str, Any] = {}
    for key, value in cli_overrides.items():
        if value is None:
            continue
        if isinstance(value, list) and not value:
            continue
        effective[key] = value

    merged = base.model_copy(update=effective)

    if merged.not_approved and not merged.open_only:
        raise ValueError("--not-approved requires --open-only")

    # In open-only mode there is no merge-date window, so the date validations
    # do not apply; --start-date / --end-date (if set) are simply ignored.
    if not merged.open_only:
        if merged.start_date is None:
            raise ValueError(
                "start-date is required (set START_DATE in .env or pass --start-date)"
            )

        if merged.end_date is None:
            merged = merged.model_copy(update={"end_date": date.today()})

        if merged.end_date < merged.start_date:
            raise ValueError("end-date must be on or after start-date")

    if not merged.orgs and not merged.repos:
        raise ValueError(
            "search scope is required: provide at least one org (--org / ORGS) "
            "or repo (--repo / REPOS)"
        )

    return merged
