from __future__ import annotations

import csv
import re
from datetime import UTC, date, datetime
from pathlib import Path

from pr_report.csv_writer import write_csv
from pr_report.github_client import PullRequest

EXPECTED_HEADER = [
    "PR Title",
    "repository",
    "authors",
    "pr open date",
    "pr merge date",
    "pr elapsed days",
    "amount of comments",
    "approved-to-merged days",
    "PR link",
]


def _pr(**overrides: object) -> PullRequest:
    base = dict(
        id=1,
        title="Some PR",
        repository="org1/alpha",
        author="alice",
        created_at=datetime(2026, 1, 1, 12, 0, tzinfo=UTC),
        merged_at=datetime(2026, 1, 5, 9, 30, tzinfo=UTC),
        comments=3,
        review_comments=4,
        url="https://github.com/org1/alpha/pull/1",
        first_reviewed_at=datetime(2026, 1, 3, 12, 0, tzinfo=UTC),
    )
    base.update(overrides)
    return PullRequest(**base)  # type: ignore[arg-type]


def test_header_matches_spec(tmp_path: Path) -> None:
    path = write_csv([], output_dir=tmp_path, start=date(2026, 1, 1), end=date(2026, 1, 31))
    with path.open(newline="") as fh:
        rows = list(csv.reader(fh))
    assert rows == [EXPECTED_HEADER]


def test_row_columns_and_formatting(tmp_path: Path) -> None:
    pr = _pr()
    path = write_csv([pr], output_dir=tmp_path, start=date(2026, 1, 1), end=date(2026, 1, 31))
    with path.open(newline="") as fh:
        rows = list(csv.reader(fh))
    assert rows[0] == EXPECTED_HEADER
    assert rows[1] == [
        "Some PR", "org1/alpha", "alice",
        "2026-01-01", "2026-01-05", "4", "7", "2",
        "https://github.com/org1/alpha/pull/1",
    ]


def test_elapsed_days_is_calendar_days(tmp_path: Path) -> None:
    # 18:00 -> 02:00 next day is 1 calendar day
    pr = _pr(
        created_at=datetime(2026, 1, 1, 18, 0, tzinfo=UTC),
        merged_at=datetime(2026, 1, 2, 2, 0, tzinfo=UTC),
    )
    path = write_csv([pr], output_dir=tmp_path, start=date(2026, 1, 1), end=date(2026, 1, 31))
    rows = list(csv.reader(path.open(newline="")))
    assert rows[1][EXPECTED_HEADER.index("pr elapsed days")] == "1"


def test_filename_pattern(tmp_path: Path) -> None:
    path = write_csv([], output_dir=tmp_path, start=date(2026, 1, 1), end=date(2026, 3, 31))
    assert path.parent == tmp_path
    assert re.fullmatch(
        r"prs_2026-01-01_to_2026-03-31_\d{8}T\d{6}\.csv",
        path.name,
    ), path.name


def test_creates_output_dir_if_missing(tmp_path: Path) -> None:
    target = tmp_path / "nested" / "deeper"
    assert not target.exists()
    path = write_csv([], output_dir=target, start=date(2026, 1, 1), end=date(2026, 1, 31))
    assert path.parent == target
    assert target.is_dir()


def test_approved_to_merged_falls_back_to_elapsed_when_never_reviewed(tmp_path: Path) -> None:
    # created 2026-01-01 12:00 -> merged 2026-01-05 09:30 == 4 elapsed calendar days.
    pr = _pr(first_reviewed_at=None)
    path = write_csv([pr], output_dir=tmp_path, start=date(2026, 1, 1), end=date(2026, 1, 31))
    rows = list(csv.reader(path.open(newline="")))
    assert rows[1][EXPECTED_HEADER.index("approved-to-merged days")] == "4"


def test_approved_to_merged_zero_when_approved_same_day_as_merge(tmp_path: Path) -> None:
    pr = _pr(first_reviewed_at=datetime(2026, 1, 5, 8, 0, tzinfo=UTC))
    path = write_csv([pr], output_dir=tmp_path, start=date(2026, 1, 1), end=date(2026, 1, 31))
    rows = list(csv.reader(path.open(newline="")))
    assert rows[1][EXPECTED_HEADER.index("approved-to-merged days")] == "0"


def test_open_only_row_blanks_merge_columns_and_uses_run_date_for_elapsed(
    tmp_path: Path,
) -> None:
    pr = _pr(
        created_at=datetime(2026, 1, 1, 12, 0, tzinfo=UTC),
        merged_at=None,
        first_reviewed_at=None,
    )
    path = write_csv(
        [pr],
        output_dir=tmp_path,
        open_only=True,
        run_date=date(2026, 1, 11),
    )
    rows = list(csv.reader(path.open(newline="")))
    assert rows[0] == EXPECTED_HEADER
    row = rows[1]
    assert row[EXPECTED_HEADER.index("pr merge date")] == ""
    assert row[EXPECTED_HEADER.index("approved-to-merged days")] == ""
    # 2026-01-11 - 2026-01-01 = 10 calendar days
    assert row[EXPECTED_HEADER.index("pr elapsed days")] == "10"
    assert row[EXPECTED_HEADER.index("pr open date")] == "2026-01-01"


def test_open_only_filename_uses_run_date(tmp_path: Path) -> None:
    path = write_csv(
        [], output_dir=tmp_path, open_only=True, run_date=date(2026, 6, 10)
    )
    assert path.parent == tmp_path
    assert re.fullmatch(
        r"open_prs_2026-06-10_\d{8}T\d{6}\.csv",
        path.name,
    ), path.name


def test_multiple_rows_preserve_order(tmp_path: Path) -> None:
    prs = [
        _pr(id=1, title="First"),
        _pr(id=2, title="Second", author="bob"),
        _pr(id=3, title="Third", author="carol", comments=0, review_comments=0),
    ]
    path = write_csv(prs, output_dir=tmp_path, start=date(2026, 1, 1), end=date(2026, 1, 31))
    rows = list(csv.reader(path.open(newline="")))
    titles = [r[0] for r in rows[1:]]
    assert titles == ["First", "Second", "Third"]
    assert rows[3][EXPECTED_HEADER.index("amount of comments")] == "0"
