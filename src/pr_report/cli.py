from __future__ import annotations

import argparse
import logging
import sys
from datetime import date
from pathlib import Path
from typing import Any

from pr_report.settings import Settings, resolve_settings, split_csv


def _parse_iso_date(value: str) -> date:
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"expected YYYY-MM-DD, got {value!r}") from exc


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="pr-report",
        description="Export merged GitHub PRs in a date range to CSV.",
    )
    parser.add_argument(
        "--authors",
        dest="authors",
        action="append",
        default=None,
        metavar="LOGIN",
        help="GitHub login to filter by (repeatable; or pass comma-separated).",
    )
    parser.add_argument(
        "--start-date",
        dest="start_date",
        type=_parse_iso_date,
        default=None,
        help="Inclusive lower bound on PR creation date (YYYY-MM-DD).",
    )
    parser.add_argument(
        "--end-date",
        dest="end_date",
        type=_parse_iso_date,
        default=None,
        help="Inclusive upper bound on PR merge date (YYYY-MM-DD, default: today).",
    )
    parser.add_argument(
        "--org",
        dest="orgs",
        action="append",
        default=None,
        metavar="ORG",
        help="Org to scope search to (repeatable; or pass comma-separated).",
    )
    parser.add_argument(
        "--repo",
        dest="repos",
        action="append",
        default=None,
        metavar="OWNER/NAME",
        help="Repo to scope search to (repeatable; or pass comma-separated).",
    )
    parser.add_argument(
        "--output-dir",
        dest="output_dir",
        type=Path,
        default=None,
        help="Directory to write the CSV file into (created if missing).",
    )
    parser.add_argument(
        "--open-only",
        dest="open_only",
        action="store_true",
        default=None,
        help=(
            "List all currently-open PRs for the scope, ignoring the date window. "
            "'pr merge date' and 'approved-to-merged days' are left blank; "
            "'pr elapsed days' counts from creation to today."
        ),
    )
    parser.add_argument(
        "--not-approved",
        dest="not_approved",
        action="store_true",
        default=None,
        help=(
            "Only include open PRs that have no approval yet. "
            "Requires --open-only."
        ),
    )
    return parser


def _flatten_csv_list(values: list[str] | None) -> list[str]:
    if not values:
        return []
    out: list[str] = []
    for v in values:
        out.extend(split_csv(v))
    return out


def parse_args(argv: list[str]) -> dict[str, Any]:
    ns = build_parser().parse_args(argv)
    return {
        "authors": _flatten_csv_list(ns.authors),
        "start_date": ns.start_date,
        "end_date": ns.end_date,
        "orgs": _flatten_csv_list(ns.orgs),
        "repos": _flatten_csv_list(ns.repos),
        "output_dir": ns.output_dir,
        "open_only": ns.open_only,
        "not_approved": ns.not_approved,
    }


def main(argv: list[str] | None = None) -> int:
    from pr_report.csv_writer import write_csv
    from pr_report.github_client import search_merged_prs

    logging.basicConfig(level=logging.INFO, format="%(message)s")
    log = logging.getLogger("pr-report")

    overrides = parse_args(sys.argv[1:] if argv is None else argv)
    try:
        base = Settings()  # type: ignore[call-arg]
        settings = resolve_settings(base, overrides)
    except Exception as exc:
        log.error("configuration error: %s", exc)
        return 2

    if settings.open_only:
        log.info(
            "searching open PRs%s authors=%s orgs=%s repos=%s",
            " (not approved)" if settings.not_approved else "",
            settings.authors or "<any>",
            settings.orgs or "<none>",
            settings.repos or "<none>",
        )
    else:
        log.info(
            "searching merged PRs %s..%s authors=%s orgs=%s repos=%s",
            settings.start_date,
            settings.end_date,
            settings.authors or "<any>",
            settings.orgs or "<none>",
            settings.repos or "<none>",
        )
        assert settings.start_date is not None and settings.end_date is not None  # narrowed

    prs = search_merged_prs(
        token=settings.github_token,
        start=settings.start_date,
        end=settings.end_date,
        authors=settings.authors,
        orgs=settings.orgs,
        repos=settings.repos,
        open_only=settings.open_only,
        not_approved=settings.not_approved,
    )
    run_date = date.today()
    output_path = write_csv(
        prs,
        output_dir=settings.output_dir,
        start=settings.start_date,
        end=settings.end_date,
        open_only=settings.open_only,
        run_date=run_date,
    )
    log.info("wrote %d rows to %s", len(prs), output_path)
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
