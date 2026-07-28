from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest
from pydantic import SecretStr, ValidationError

from pr_report.settings import Settings, resolve_settings


def _write_env(tmp_path: Path, content: str) -> Path:
    env = tmp_path / ".env"
    env.write_text(content)
    return env


def test_loads_required_fields_from_env(tmp_path: Path) -> None:
    env_file = _write_env(
        tmp_path,
        "GITHUB_TOKEN=tok\nSTART_DATE=2026-01-01\nORGS=org1\n",
    )
    s = Settings(_env_file=env_file)
    assert s.github_token.get_secret_value() == "tok"
    assert s.start_date == date(2026, 1, 1)
    assert s.orgs == ["org1"]
    assert s.repos == []
    assert s.authors == []
    assert s.end_date is None


def test_comma_separated_lists_parsed(tmp_path: Path) -> None:
    env_file = _write_env(
        tmp_path,
        "GITHUB_TOKEN=t\nAUTHORS=alice, bob ,carol\nORGS=org1,org2\nREPOS=a/b,c/d\n",
    )
    s = Settings(_env_file=env_file)
    assert s.authors == ["alice", "bob", "carol"]
    assert s.orgs == ["org1", "org2"]
    assert s.repos == ["a/b", "c/d"]


def test_empty_list_envs_yield_empty_lists(tmp_path: Path) -> None:
    env_file = _write_env(tmp_path, "GITHUB_TOKEN=t\nAUTHORS=\nORGS=\nREPOS=\n")
    s = Settings(_env_file=env_file)
    assert s.authors == []
    assert s.orgs == []
    assert s.repos == []


def test_missing_token_raises(tmp_path: Path) -> None:
    env_file = _write_env(tmp_path, "START_DATE=2026-01-01\n")
    with pytest.raises(ValidationError):
        Settings(_env_file=env_file)


def test_resolve_settings_applies_cli_overrides(tmp_path: Path) -> None:
    env_file = _write_env(
        tmp_path,
        "GITHUB_TOKEN=tok\nSTART_DATE=2026-01-01\nORGS=org1\nAUTHORS=alice\n",
    )
    base = Settings(_env_file=env_file)
    resolved = resolve_settings(
        base,
        cli_overrides={
            "start_date": date(2026, 4, 1),
            "end_date": date(2026, 4, 30),
            "authors": ["bob"],
        },
    )
    assert resolved.start_date == date(2026, 4, 1)
    assert resolved.end_date == date(2026, 4, 30)
    assert resolved.authors == ["bob"]
    assert resolved.orgs == ["org1"]
    assert resolved.github_token.get_secret_value() == "tok"


def test_resolve_settings_ignores_none_and_empty_overrides(tmp_path: Path) -> None:
    env_file = _write_env(
        tmp_path,
        "GITHUB_TOKEN=tok\nSTART_DATE=2026-01-01\nORGS=org1\nAUTHORS=alice\n",
    )
    base = Settings(_env_file=env_file)
    resolved = resolve_settings(
        base,
        cli_overrides={
            "start_date": None,
            "end_date": None,
            "authors": [],
            "orgs": None,
        },
    )
    assert resolved.start_date == date(2026, 1, 1)
    assert resolved.authors == ["alice"]
    assert resolved.orgs == ["org1"]


def test_resolve_settings_requires_start_date(tmp_path: Path) -> None:
    env_file = _write_env(tmp_path, "GITHUB_TOKEN=tok\nORGS=org1\n")
    base = Settings(_env_file=env_file)
    with pytest.raises(ValueError, match="start[- ]date"):
        resolve_settings(base, cli_overrides={})


def test_resolve_settings_defaults_end_date_to_today(tmp_path: Path) -> None:
    env_file = _write_env(tmp_path, "GITHUB_TOKEN=tok\nSTART_DATE=2026-01-01\nORGS=org1\n")
    base = Settings(_env_file=env_file)
    resolved = resolve_settings(base, cli_overrides={})
    assert resolved.end_date == date.today()


def test_resolve_settings_rejects_inverted_range(tmp_path: Path) -> None:
    env_file = _write_env(tmp_path, "GITHUB_TOKEN=tok\nSTART_DATE=2026-05-01\nORGS=org1\n")
    base = Settings(_env_file=env_file)
    with pytest.raises(ValueError, match="end[- ]date"):
        resolve_settings(base, cli_overrides={"end_date": date(2026, 4, 1)})


def test_resolve_settings_requires_scope(tmp_path: Path) -> None:
    env_file = _write_env(tmp_path, "GITHUB_TOKEN=tok\nSTART_DATE=2026-01-01\n")
    base = Settings(_env_file=env_file)
    with pytest.raises(ValueError, match="org.*repo"):
        resolve_settings(base, cli_overrides={})


def test_resolve_settings_open_only_does_not_require_start_date(tmp_path: Path) -> None:
    env_file = _write_env(tmp_path, "GITHUB_TOKEN=tok\nORGS=org1\n")
    base = Settings(_env_file=env_file)
    resolved = resolve_settings(base, cli_overrides={"open_only": True})
    assert resolved.open_only is True
    assert resolved.start_date is None


def test_resolve_settings_open_only_still_requires_scope(tmp_path: Path) -> None:
    env_file = _write_env(tmp_path, "GITHUB_TOKEN=tok\n")
    base = Settings(_env_file=env_file)
    with pytest.raises(ValueError, match="org.*repo"):
        resolve_settings(base, cli_overrides={"open_only": True})


def test_resolve_settings_not_approved_requires_open_only(tmp_path: Path) -> None:
    env_file = _write_env(tmp_path, "GITHUB_TOKEN=tok\nORGS=org1\n")
    base = Settings(_env_file=env_file)
    with pytest.raises(ValueError, match="open[- ]only"):
        resolve_settings(base, cli_overrides={"not_approved": True})


def test_resolve_settings_not_approved_with_open_only_ok(tmp_path: Path) -> None:
    env_file = _write_env(tmp_path, "GITHUB_TOKEN=tok\nORGS=org1\n")
    base = Settings(_env_file=env_file)
    resolved = resolve_settings(
        base, cli_overrides={"open_only": True, "not_approved": True}
    )
    assert resolved.open_only is True
    assert resolved.not_approved is True


def test_settings_token_is_secret(tmp_path: Path) -> None:
    env_file = _write_env(tmp_path, "GITHUB_TOKEN=verysecret\nSTART_DATE=2026-01-01\nORGS=l\n")
    s = Settings(_env_file=env_file)
    assert isinstance(s.github_token, SecretStr)
    assert "verysecret" not in repr(s)
