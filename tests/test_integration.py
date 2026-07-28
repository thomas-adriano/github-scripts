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
            "number": 42,
            "title": "Add widget",
            "user": {"login": "alice"},
            "created_at": "2026-04-01T10:00:00Z",
            "merged_at": "2026-04-03T12:00:00Z",
            "comments": 2,
            "review_comments": 5,
            "html_url": "https://github.com/org1/alpha/pull/42",
            "base": {"repo": {"full_name": "org1/alpha"}},
        },
    )
    httpx_mock.add_response(
        url="https://api.github.com/repos/org1/alpha/pulls/42/reviews",
        json=[{"state": "APPROVED", "submitted_at": "2026-04-02T10:00:00Z"}],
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
        "pr elapsed days", "amount of comments", "approved-to-merged days", "PR link",
    ]
    assert rows[1] == [
        "Add widget", "org1/alpha", "alice",
        "2026-04-01", "2026-04-03", "2", "7", "1",
        "https://github.com/org1/alpha/pull/42",
    ]


def test_end_to_end_open_only_writes_csv(
    env_file: Path,
    httpx_mock: HTTPXMock,
) -> None:
    # Open PR: no merged_at, no date window, no reviews call expected.
    httpx_mock.add_response(
        url=re.compile(r".*search/issues.*page=1.*"),
        json={
            "total_count": 1,
            "incomplete_results": False,
            "items": [
                {
                    "id": 555,
                    "number": 7,
                    "title": "Open work",
                    "user": {"login": "alice"},
                    "created_at": "2026-06-01T10:00:00Z",
                    "comments": 1,
                    "repository_url": "https://api.github.com/repos/org1/alpha",
                    "pull_request": {"url": "https://api.github.com/repos/org1/alpha/pulls/7"},
                }
            ],
        },
    )
    httpx_mock.add_response(
        url="https://api.github.com/repos/org1/alpha/pulls/7",
        json={
            "id": 555,
            "number": 7,
            "title": "Open work",
            "user": {"login": "alice"},
            "created_at": "2026-06-01T10:00:00Z",
            "merged_at": None,
            "comments": 1,
            "review_comments": 2,
            "html_url": "https://github.com/org1/alpha/pull/7",
            "base": {"repo": {"full_name": "org1/alpha"}},
        },
    )

    rc = main(["--open-only", "--authors", "alice"])
    assert rc == 0

    output_dir = Path(os.getcwd()) / "out"
    csvs = list(output_dir.glob("*.csv"))
    assert len(csvs) == 1
    assert csvs[0].name.startswith("open_prs_")
    rows = list(csv.reader(csvs[0].open(newline="")))
    assert rows[0] == [
        "PR Title", "repository", "authors", "pr open date", "pr merge date",
        "pr elapsed days", "amount of comments", "approved-to-merged days", "PR link",
    ]
    row = rows[1]
    assert row[0] == "Open work"
    assert row[rows[0].index("pr merge date")] == ""
    assert row[rows[0].index("approved-to-merged days")] == ""
    assert row[rows[0].index("amount of comments")] == "3"
    assert row[rows[0].index("PR link")] == "https://github.com/org1/alpha/pull/7"
    # No reviews endpoint should have been hit in open-only mode.
    assert not [r for r in httpx_mock.get_requests() if r.url.path.endswith("/reviews")]


def test_end_to_end_open_only_not_approved_excludes_approved(
    env_file: Path,
    httpx_mock: HTTPXMock,
) -> None:
    httpx_mock.add_response(
        url=re.compile(r".*search/issues.*page=1.*"),
        json={
            "total_count": 2,
            "incomplete_results": False,
            "items": [
                {
                    "id": 100,
                    "number": 1,
                    "title": "Approved PR",
                    "user": {"login": "alice"},
                    "created_at": "2026-06-01T10:00:00Z",
                    "comments": 0,
                    "repository_url": "https://api.github.com/repos/org1/alpha",
                    "pull_request": {"url": "https://api.github.com/repos/org1/alpha/pulls/1"},
                },
                {
                    "id": 200,
                    "number": 2,
                    "title": "Fresh PR",
                    "user": {"login": "alice"},
                    "created_at": "2026-06-05T10:00:00Z",
                    "comments": 0,
                    "repository_url": "https://api.github.com/repos/org1/alpha",
                    "pull_request": {"url": "https://api.github.com/repos/org1/alpha/pulls/2"},
                },
            ],
        },
    )
    for number, pr_id in ((1, 100), (2, 200)):
        httpx_mock.add_response(
            url=f"https://api.github.com/repos/org1/alpha/pulls/{number}",
            json={
                "id": pr_id,
                "number": number,
                "title": "Approved PR" if number == 1 else "Fresh PR",
                "user": {"login": "alice"},
                "created_at": "2026-06-01T10:00:00Z",
                "merged_at": None,
                "comments": 0,
                "review_comments": 0,
                "html_url": f"https://github.com/org1/alpha/pull/{number}",
                "base": {"repo": {"full_name": "org1/alpha"}},
            },
        )
    httpx_mock.add_response(
        url="https://api.github.com/repos/org1/alpha/pulls/1/reviews",
        json=[{"state": "APPROVED", "submitted_at": "2026-06-02T09:00:00Z"}],
    )
    httpx_mock.add_response(
        url="https://api.github.com/repos/org1/alpha/pulls/2/reviews",
        json=[],
    )

    rc = main(["--open-only", "--not-approved", "--authors", "alice"])
    assert rc == 0

    output_dir = Path(os.getcwd()) / "out"
    csvs = list(output_dir.glob("*.csv"))
    assert len(csvs) == 1
    rows = list(csv.reader(csvs[0].open(newline="")))
    titles = [r[0] for r in rows[1:]]
    assert titles == ["Fresh PR"]


def test_end_to_end_config_error_exits_nonzero(env_file: Path) -> None:
    # No start-date in .env and not on CLI -> resolve_settings raises -> main returns 2
    env_file.write_text("GITHUB_TOKEN=tok\nORGS=org1\n")
    rc = main([])
    assert rc == 2
