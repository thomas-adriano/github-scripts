from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest

from pr_report.cli import build_parser, parse_args


def test_parses_all_flags_long_form() -> None:
    ns = parse_args(
        [
            "--authors", "alice",
            "--authors", "bob",
            "--start-date", "2026-01-01",
            "--end-date", "2026-03-31",
            "--org", "org1",
            "--repo", "owner/name",
            "--output-dir", "/tmp/out",
        ]
    )
    assert ns["authors"] == ["alice", "bob"]
    assert ns["start_date"] == date(2026, 1, 1)
    assert ns["end_date"] == date(2026, 3, 31)
    assert ns["orgs"] == ["org1"]
    assert ns["repos"] == ["owner/name"]
    assert ns["output_dir"] == Path("/tmp/out")


def test_repeatable_and_comma_separated_are_equivalent() -> None:
    repeated = parse_args(["--authors", "alice", "--authors", "bob", "--org", "x", "--org", "y"])
    csv_form = parse_args(["--authors", "alice,bob", "--org", "x,y"])
    assert repeated["authors"] == csv_form["authors"] == ["alice", "bob"]
    assert repeated["orgs"] == csv_form["orgs"] == ["x", "y"]


def test_mixed_repeat_and_csv_flatten() -> None:
    ns = parse_args(["--authors", "alice,bob", "--authors", "carol"])
    assert ns["authors"] == ["alice", "bob", "carol"]


def test_omitted_optional_flags_are_none_or_empty() -> None:
    ns = parse_args([])
    assert ns["authors"] == []
    assert ns["orgs"] == []
    assert ns["repos"] == []
    assert ns["start_date"] is None
    assert ns["end_date"] is None
    assert ns["output_dir"] is None


def test_open_only_flag_sets_true_when_present() -> None:
    ns = parse_args(["--open-only", "--org", "org1"])
    assert ns["open_only"] is True


def test_open_only_absent_is_none() -> None:
    ns = parse_args(["--org", "org1"])
    assert ns["open_only"] is None


def test_not_approved_flag_sets_true_when_present() -> None:
    ns = parse_args(["--open-only", "--not-approved", "--org", "org1"])
    assert ns["not_approved"] is True


def test_not_approved_absent_is_none() -> None:
    ns = parse_args(["--open-only", "--org", "org1"])
    assert ns["not_approved"] is None


def test_invalid_date_format_errors(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exc:
        parse_args(["--start-date", "01/01/2026"])
    assert exc.value.code == 2
    err = capsys.readouterr().err
    assert "start-date" in err.lower() or "yyyy-mm-dd" in err.lower()


def test_unknown_flag_exits_with_error() -> None:
    with pytest.raises(SystemExit) as exc:
        parse_args(["--nonsense", "x"])
    assert exc.value.code == 2


def test_help_exits_zero(capsys: pytest.CaptureFixture[str]) -> None:
    parser = build_parser()
    with pytest.raises(SystemExit) as exc:
        parser.parse_args(["--help"])
    assert exc.value.code == 0
    out = capsys.readouterr().out
    for flag in (
        "--authors", "--start-date", "--end-date",
        "--org", "--repo", "--output-dir", "--open-only", "--not-approved",
    ):
        assert flag in out
