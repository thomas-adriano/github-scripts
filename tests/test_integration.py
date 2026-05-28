from __future__ import annotations

import csv
import os
import re
from pathlib import Path

import pytest
from pytest_httpx import HTTPXMock

from pr_report.cli import main


@pytest.fixture
def env_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    # Settings() loads .env from the current working directory by default.
    # Move into a temp dir with a controlled .env so the integration test is hermetic.
    workdir = tmp_path / "work"
    workdir.mkdir()
    env = workdir / ".env"
    env.write_text(
        "GITHUB_TOKEN=integration-token\n"
        "ORGS=org1\n"
        "OUTPUT_DIR=./out\n"
    )
    monkeypatch.chdir(workdir)
    # Defensive: ensure no inherited env vars leak in.
    leak_keys = (
        "GITHUB_TOKEN", "ORGS", "REPOS", "AUTHORS",
        "START_DATE", "END_DATE", "OUTPUT_DIR",
    )
    for key in leak_keys:
        monkeypatch.delenv(key, raising=False)
    return env


def test_end_to_end_writes_csv(
    env_file: Path,
    httpx_mock: HTTPXMock,
    capsys: pytest.CaptureFixture[str],
) -> None:
    # Search response: one PR
    httpx_mock.add_response(
        url=re.compile(r".*search/issues.*page=1.*"),
        json={
            "total_count": 1,
            "incomplete_results": False,
            "items": [
                {
                    "id": 999,
                    "number": 42,
                    "title": "Add widget",
                    "user": {"login": "alice"},
                    "created_at": "2026-04-01T10:00:00Z",
                    "comments": 2,
                    "repository_url": "https://api.github.com/repos/org1/alpha",
                    "pull_request": {"url": "https://api.github.com/repos/org1/alpha/pulls/42"},
                }
            ],
        },
    )
    httpx_mock.add_response(
        url="https://api.github.com/repos/org1/alpha/pulls/42",
        json={
            "id": 999,
            "title": "Add widget",
            "user": {"login": "alice"},
            "created_at": "2026-04-01T10:00:00Z",
            "merged_at": "2026-04-03T12:00:00Z",
            "comments": 2,
            "review_comments": 5,
            "base": {"repo": {"full_name": "org1/alpha"}},
        },
    )

    rc = main(
        ["--start-date", "2026-04-01", "--end-date", "2026-04-30", "--authors", "alice"]
    )
    assert rc == 0

    output_dir = Path(os.getcwd()) / "out"
    csvs = list(output_dir.glob("*.csv"))
    assert len(csvs) == 1
    rows = list(csv.reader(csvs[0].open(newline="")))
    assert rows[0] == [
        "PR Title", "repository", "authors", "pr open date", "pr merge date",
        "pr elapsed days", "amount of comments",
    ]
    assert rows[1] == [
        "Add widget", "org1/alpha", "alice",
        "2026-04-01", "2026-04-03", "2", "7",
    ]


def test_end_to_end_config_error_exits_nonzero(env_file: Path) -> None:
    # No start-date in .env and not on CLI -> resolve_settings raises -> main returns 2
    env_file.write_text("GITHUB_TOKEN=tok\nORGS=org1\n")
    rc = main([])
    assert rc == 2
