from __future__ import annotations

import re
from datetime import UTC, date, datetime
from typing import Any

import httpx
import pytest
from pydantic import SecretStr
from pytest_httpx import HTTPXMock

from pr_report.github_client import (
    PullRequest,
    _earliest_approval,
    _earliest_review,
    _fetch_pr_reviews,
    build_query,
    search_merged_prs,
)

# ----- PullRequest dataclass -----------------------------------------------

def _make_pr(**overrides: object) -> PullRequest:
    base = dict(
        id=1,
        title="t",
        repository="org/repo",
        author="alice",
        created_at=datetime(2026, 1, 1, tzinfo=UTC),
        merged_at=datetime(2026, 1, 5, tzinfo=UTC),
        comments=0,
        review_comments=0,
        url="https://github.com/org/repo/pull/1",
        first_reviewed_at=None,
    )
    base.update(overrides)
    return PullRequest(**base)  # type: ignore[arg-type]


def test_pull_request_has_first_reviewed_at_field() -> None:
    pr = _make_pr()
    assert pr.first_reviewed_at is None


def test_pull_request_has_url_field() -> None:
    pr = _make_pr(url="https://github.com/org/repo/pull/42")
    assert pr.url == "https://github.com/org/repo/pull/42"


# ----- pure query construction ---------------------------------------------

def test_build_query_minimal() -> None:
    q = build_query(
        start=date(2026, 1, 1),
        end=date(2026, 3, 31),
        merged_by=date(2026, 3, 31),
        authors=[],
        orgs=["org1"],
        repos=[],
    )
    assert "is:pr" in q
    assert "is:merged" in q
    assert "created:2026-01-01..2026-03-31" in q
    assert "merged:<=2026-03-31" in q
    assert "org:org1" in q
    assert "author:" not in q


def test_build_query_with_users_and_repos() -> None:
    q = build_query(
        start=date(2026, 1, 1),
        end=date(2026, 1, 31),
        merged_by=date(2026, 1, 31),
        authors=["alice", "bob"],
        orgs=[],
        repos=["owner/foo", "owner/bar"],
    )
    assert "author:alice" in q
    assert "author:bob" in q
    assert "repo:owner/foo" in q
    assert "repo:owner/bar" in q


def test_build_query_requires_scope() -> None:
    with pytest.raises(ValueError, match="scope"):
        build_query(
            start=date(2026, 1, 1),
            end=date(2026, 1, 31),
            merged_by=date(2026, 1, 31),
            authors=[],
            orgs=[],
            repos=[],
        )


def test_build_query_open_only_uses_is_open_and_drops_date_window() -> None:
    q = build_query(
        start=None,
        end=None,
        authors=["alice"],
        orgs=["org1"],
        repos=[],
        open_only=True,
    )
    assert "is:pr" in q
    assert "is:open" in q
    assert "is:merged" not in q
    assert "created:" not in q
    assert "author:alice" in q
    assert "org:org1" in q


def test_build_query_open_only_still_requires_scope() -> None:
    with pytest.raises(ValueError, match="scope"):
        build_query(
            start=None,
            end=None,
            authors=["alice"],
            orgs=[],
            repos=[],
            open_only=True,
        )


# ----- _fetch_pr_reviews ----------------------------------------------------

def test_fetch_pr_reviews_returns_raw_review_list(httpx_mock: HTTPXMock) -> None:
    detail = {
        "number": 10,
        "base": {"repo": {"full_name": "org1/alpha"}},
    }
    reviews = [{"state": "APPROVED", "submitted_at": "2026-01-05T08:00:00Z"}]
    httpx_mock.add_response(
        url="https://api.github.com/repos/org1/alpha/pulls/10/reviews",
        json=reviews,
    )
    client = httpx.Client(base_url="https://api.github.com")
    try:
        result = _fetch_pr_reviews(client, detail, {})
    finally:
        client.close()
    assert result == reviews


# ----- _earliest_approval / _earliest_review pure helpers -------------------

def test_earliest_approval_ignores_non_approved_reviews() -> None:
    reviews = [
        {"state": "APPROVED", "submitted_at": "2026-01-05T08:00:00Z"},
        {"state": "APPROVED", "submitted_at": "2026-01-03T12:00:00Z"},
        {"state": "COMMENTED", "submitted_at": "2026-01-02T10:00:00Z"},
    ]
    assert _earliest_approval(reviews) == datetime(2026, 1, 3, 12, 0, tzinfo=UTC)


def test_earliest_approval_returns_none_when_no_approvals() -> None:
    reviews = [{"state": "COMMENTED", "submitted_at": "2026-01-02T10:00:00Z"}]
    assert _earliest_approval(reviews) is None


def test_earliest_review_counts_any_state() -> None:
    reviews = [
        {"state": "APPROVED", "submitted_at": "2026-01-05T08:00:00Z"},
        {"state": "COMMENTED", "submitted_at": "2026-01-02T10:00:00Z"},
    ]
    assert _earliest_review(reviews) == datetime(2026, 1, 2, 10, 0, tzinfo=UTC)


def test_earliest_review_returns_none_when_no_reviews() -> None:
    assert _earliest_review([]) is None


# ----- helpers --------------------------------------------------------------

def _search_item(
    *,
    pr_id: int,
    number: int,
    title: str,
    author: str,
    repo: str = "org1/alpha",
    created_at: str = "2026-01-10T10:00:00Z",
    comments: int = 4,
) -> dict[str, Any]:
    return {
        "id": pr_id,
        "number": number,
        "title": title,
        "user": {"login": author},
        "created_at": created_at,
        "comments": comments,
        "repository_url": f"https://api.github.com/repos/{repo}",
        "pull_request": {"url": f"https://api.github.com/repos/{repo}/pulls/{number}"},
    }


def _pr_detail(
    *,
    pr_id: int,
    number: int | None = None,
    title: str,
    author: str,
    repo: str = "org1/alpha",
    created_at: str = "2026-01-10T10:00:00Z",
    merged_at: str | None = "2026-01-12T18:00:00Z",
    comments: int = 4,
    review_comments: int = 6,
) -> dict[str, Any]:
    return {
        "id": pr_id,
        "number": number if number is not None else pr_id,
        "title": title,
        "user": {"login": author},
        "created_at": created_at,
        "merged_at": merged_at,
        "comments": comments,
        "review_comments": review_comments,
        "html_url": f"https://github.com/{repo}/pull/{number if number is not None else pr_id}",
        "base": {"repo": {"full_name": repo}},
    }


def _search_response(items: list[dict[str, Any]], total_count: int | None = None) -> dict[str, Any]:
    return {
        "total_count": total_count if total_count is not None else len(items),
        "incomplete_results": False,
        "items": items,
    }


# ----- end-to-end fetch with mocked HTTP -----------------------------------

def test_search_merged_prs_single_page(httpx_mock: HTTPXMock) -> None:
    items = [_search_item(pr_id=1, number=10, title="Hello", author="alice")]
    httpx_mock.add_response(
        url=httpx.URL("https://api.github.com/search/issues", params={
            "q": build_query(
                start=date(2026, 1, 1), end=date(2026, 1, 31), merged_by=date(2026, 1, 31),
                authors=[], orgs=["org1"], repos=[],
            ),
            "per_page": "100",
            "page": "1",
        }),
        json=_search_response(items, total_count=1),
    )
    httpx_mock.add_response(
        url="https://api.github.com/repos/org1/alpha/pulls/10",
        json=_pr_detail(
            pr_id=1, number=10, title="Hello", author="alice",
            created_at="2026-01-10T10:00:00Z",
            merged_at="2026-01-12T18:00:00Z",
            comments=4, review_comments=6,
        ),
    )
    httpx_mock.add_response(
        url="https://api.github.com/repos/org1/alpha/pulls/10/reviews",
        json=[],
    )

    prs = search_merged_prs(
        token=SecretStr("tok"),
        start=date(2026, 1, 1), end=date(2026, 1, 31),
        authors=[], orgs=["org1"], repos=[],
    )

    assert len(prs) == 1
    pr = prs[0]
    assert isinstance(pr, PullRequest)
    assert pr.title == "Hello"
    assert pr.repository == "org1/alpha"
    assert pr.author == "alice"
    assert pr.created_at == datetime(2026, 1, 10, 10, 0, tzinfo=UTC)
    assert pr.merged_at == datetime(2026, 1, 12, 18, 0, tzinfo=UTC)
    assert pr.comments == 4
    assert pr.review_comments == 6


def test_search_merged_prs_paginates(httpx_mock: HTTPXMock) -> None:
    def items(start: int, stop: int) -> list[dict[str, Any]]:
        return [
            _search_item(pr_id=i, number=i, title=f"PR {i}", author="alice")
            for i in range(start, stop)
        ]
    page1 = items(1, 101)
    page2 = items(101, 151)

    httpx_mock.add_response(
        url=re.compile(r".*search/issues.*page=1.*"),
        json=_search_response(page1, total_count=150),
    )
    httpx_mock.add_response(
        url=re.compile(r".*search/issues.*page=2.*"),
        json=_search_response(page2, total_count=150),
    )
    for i in range(1, 151):
        httpx_mock.add_response(
            url=f"https://api.github.com/repos/org1/alpha/pulls/{i}",
            json=_pr_detail(pr_id=i, number=i, title=f"PR {i}", author="alice"),
        )
        httpx_mock.add_response(
            url=f"https://api.github.com/repos/org1/alpha/pulls/{i}/reviews",
            json=[],
        )

    prs = search_merged_prs(
        token=SecretStr("tok"),
        start=date(2026, 1, 1), end=date(2026, 1, 31),
        authors=[], orgs=["org1"], repos=[],
    )
    assert len(prs) == 150
    assert {pr.title for pr in prs[:3]} == {"PR 1", "PR 2", "PR 3"}


def test_search_merged_prs_bisects_when_over_1000(httpx_mock: HTTPXMock) -> None:
    """Full month reports 1500; bisect into Jan 1..Jan 16 and Jan 17..Jan 31."""
    # First call (full range) reports overflow
    httpx_mock.add_response(
        url=re.compile(r".*search/issues.*created%3A2026-01-01\.\.2026-01-31.*page=1.*"),
        json=_search_response([], total_count=1500),
    )
    # Left half: returns one PR
    left_item = _search_item(pr_id=1, number=1, title="L", author="alice")
    httpx_mock.add_response(
        url=re.compile(r".*search/issues.*created%3A2026-01-01\.\.2026-01-16.*page=1.*"),
        json=_search_response([left_item], total_count=1),
    )
    # Right half: returns one PR
    right_item = _search_item(pr_id=2, number=2, title="R", author="alice",
                              created_at="2026-01-20T10:00:00Z")
    httpx_mock.add_response(
        url=re.compile(r".*search/issues.*created%3A2026-01-17\.\.2026-01-31.*page=1.*"),
        json=_search_response([right_item], total_count=1),
    )
    httpx_mock.add_response(
        url="https://api.github.com/repos/org1/alpha/pulls/1",
        json=_pr_detail(pr_id=1, number=1, title="L", author="alice"),
    )
    httpx_mock.add_response(
        url="https://api.github.com/repos/org1/alpha/pulls/1/reviews",
        json=[],
    )
    httpx_mock.add_response(
        url="https://api.github.com/repos/org1/alpha/pulls/2",
        json=_pr_detail(pr_id=2, number=2, title="R", author="alice",
                        created_at="2026-01-20T10:00:00Z",
                        merged_at="2026-01-22T10:00:00Z"),
    )
    httpx_mock.add_response(
        url="https://api.github.com/repos/org1/alpha/pulls/2/reviews",
        json=[],
    )

    prs = search_merged_prs(
        token=SecretStr("tok"),
        start=date(2026, 1, 1), end=date(2026, 1, 31),
        authors=[], orgs=["org1"], repos=[],
    )
    titles = sorted(pr.title for pr in prs)
    assert titles == ["L", "R"]

    # merged_by must stay pinned to the original END_DATE on both halves, not
    # shift to the bisection midpoint — otherwise a PR created early but merged
    # late would fall through the gap between the two sub-windows.
    search_requests = [
        r for r in httpx_mock.get_requests() if r.url.path.endswith("/search/issues")
    ]
    for r in search_requests:
        assert "merged%3A%3C%3D2026-01-31" in str(r.url), r.url


def test_search_merged_prs_dedupes_by_id(httpx_mock: HTTPXMock) -> None:
    dup = _search_item(pr_id=42, number=7, title="Dup", author="alice")
    httpx_mock.add_response(
        url=re.compile(r".*search/issues.*"),
        json=_search_response([dup, dup], total_count=2),
    )
    httpx_mock.add_response(
        url="https://api.github.com/repos/org1/alpha/pulls/7",
        json=_pr_detail(pr_id=42, number=7, title="Dup", author="alice"),
        is_reusable=True,
    )
    httpx_mock.add_response(
        url="https://api.github.com/repos/org1/alpha/pulls/7/reviews",
        json=[],
    )

    prs = search_merged_prs(
        token=SecretStr("tok"),
        start=date(2026, 1, 1), end=date(2026, 1, 31),
        authors=[], orgs=["org1"], repos=[],
    )
    assert len(prs) == 1
    assert prs[0].id == 42


def test_single_day_overflow_logs_warning(
    httpx_mock: HTTPXMock, caplog: pytest.LogCaptureFixture
) -> None:
    """When the smallest possible window (a single day) still exceeds the cap,
    bisection can't help. The user must be told that results are truncated."""
    httpx_mock.add_response(
        url=re.compile(r".*search/issues.*created%3A2026-01-15\.\.2026-01-15.*"),
        json=_search_response([], total_count=1500),
        is_reusable=True,
    )
    with caplog.at_level("WARNING", logger="pr_report.github_client"):
        search_merged_prs(
            token=SecretStr("tok"),
            start=date(2026, 1, 15), end=date(2026, 1, 15),
            authors=[], orgs=["org1"], repos=[],
        )
    assert any("truncated" in r.message.lower() or "cap" in r.message.lower()
               for r in caplog.records), caplog.records


def test_passed_client_headers_are_not_mutated(httpx_mock: HTTPXMock) -> None:
    """If a caller passes their own httpx.Client, we must not leak our auth
    token onto that client for use by unrelated callers."""
    httpx_mock.add_response(
        url=re.compile(r".*search/issues.*"),
        json=_search_response([], total_count=0),
    )
    caller_client = httpx.Client(base_url="https://api.github.com")
    headers_before = dict(caller_client.headers)
    try:
        search_merged_prs(
            token=SecretStr("leak-me-not"),
            start=date(2026, 1, 1), end=date(2026, 1, 31),
            authors=[], orgs=["org1"], repos=[],
            client=caller_client,
        )
    finally:
        caller_client.close()
    assert dict(caller_client.headers) == headers_before


def test_request_carries_auth_header(httpx_mock: HTTPXMock) -> None:
    httpx_mock.add_response(
        url=re.compile(r".*search/issues.*"),
        json=_search_response([], total_count=0),
    )
    search_merged_prs(
        token=SecretStr("supersecret"),
        start=date(2026, 1, 1), end=date(2026, 1, 31),
        authors=[], orgs=["org1"], repos=[],
    )
    requests = httpx_mock.get_requests()
    assert requests, "expected at least one HTTP request"
    auth = requests[0].headers.get("Authorization")
    assert auth == "Bearer supersecret"
    assert requests[0].headers.get("Accept") == "application/vnd.github+json"


def test_search_merged_prs_populates_first_reviewed_at(httpx_mock: HTTPXMock) -> None:
    items = [_search_item(pr_id=1, number=10, title="Approved PR", author="alice")]
    httpx_mock.add_response(
        url=re.compile(r".*search/issues.*"),
        json=_search_response(items, total_count=1),
    )
    httpx_mock.add_response(
        url="https://api.github.com/repos/org1/alpha/pulls/10",
        json=_pr_detail(pr_id=1, number=10, title="Approved PR", author="alice"),
    )
    httpx_mock.add_response(
        url="https://api.github.com/repos/org1/alpha/pulls/10/reviews",
        json=[{"state": "APPROVED", "submitted_at": "2026-01-11T09:00:00Z"}],
    )

    prs = search_merged_prs(
        token=SecretStr("tok"),
        start=date(2026, 1, 1), end=date(2026, 1, 31),
        authors=[], orgs=["org1"], repos=[],
    )

    assert len(prs) == 1
    assert prs[0].first_reviewed_at == datetime(2026, 1, 11, 9, 0, tzinfo=UTC)


def test_search_merged_prs_first_reviewed_at_counts_non_approved_reviews(
    httpx_mock: HTTPXMock,
) -> None:
    """A merged PR reviewed only with comments (no formal Approve) still gets
    a first-reviewed-at timestamp, so approved-to-merged isn't blanked."""
    items = [_search_item(pr_id=1, number=10, title="Commented PR", author="alice")]
    httpx_mock.add_response(
        url=re.compile(r".*search/issues.*"),
        json=_search_response(items, total_count=1),
    )
    httpx_mock.add_response(
        url="https://api.github.com/repos/org1/alpha/pulls/10",
        json=_pr_detail(pr_id=1, number=10, title="Commented PR", author="alice"),
    )
    httpx_mock.add_response(
        url="https://api.github.com/repos/org1/alpha/pulls/10/reviews",
        json=[{"state": "COMMENTED", "submitted_at": "2026-01-11T09:00:00Z"}],
    )

    prs = search_merged_prs(
        token=SecretStr("tok"),
        start=date(2026, 1, 1), end=date(2026, 1, 31),
        authors=[], orgs=["org1"], repos=[],
    )

    assert len(prs) == 1
    assert prs[0].first_reviewed_at == datetime(2026, 1, 11, 9, 0, tzinfo=UTC)


def test_search_merged_prs_populates_url(httpx_mock: HTTPXMock) -> None:
    items = [_search_item(pr_id=1, number=10, title="Some PR", author="alice")]
    httpx_mock.add_response(
        url=re.compile(r".*search/issues.*"),
        json=_search_response(items, total_count=1),
    )
    httpx_mock.add_response(
        url="https://api.github.com/repos/org1/alpha/pulls/10",
        json=_pr_detail(pr_id=1, number=10, title="Some PR", author="alice"),
    )
    httpx_mock.add_response(
        url="https://api.github.com/repos/org1/alpha/pulls/10/reviews",
        json=[],
    )

    prs = search_merged_prs(
        token=SecretStr("tok"),
        start=date(2026, 1, 1), end=date(2026, 1, 31),
        authors=[], orgs=["org1"], repos=[],
    )

    assert len(prs) == 1
    assert prs[0].url == "https://github.com/org1/alpha/pull/10"


# ----- open-only mode -------------------------------------------------------

def test_search_open_only_queries_is_open(httpx_mock: HTTPXMock) -> None:
    httpx_mock.add_response(
        url=re.compile(r".*search/issues.*"),
        json=_search_response([], total_count=0),
    )
    search_merged_prs(
        token=SecretStr("tok"),
        start=None, end=None,
        authors=["alice"], orgs=["org1"], repos=[],
        open_only=True,
    )
    requests = httpx_mock.get_requests()
    assert requests, "expected at least one HTTP request"
    query = requests[0].url.params["q"]
    assert "is:open" in query
    assert "is:merged" not in query
    assert "created:" not in query


def test_search_open_only_sets_merged_and_approved_to_none(httpx_mock: HTTPXMock) -> None:
    items = [_search_item(pr_id=1, number=10, title="Open PR", author="alice")]
    httpx_mock.add_response(
        url=re.compile(r".*search/issues.*"),
        json=_search_response(items, total_count=1),
    )
    httpx_mock.add_response(
        url="https://api.github.com/repos/org1/alpha/pulls/10",
        json=_pr_detail(
            pr_id=1, number=10, title="Open PR", author="alice", merged_at=None
        ),
    )

    prs = search_merged_prs(
        token=SecretStr("tok"),
        start=None, end=None,
        authors=[], orgs=["org1"], repos=[],
        open_only=True,
    )

    assert len(prs) == 1
    assert prs[0].merged_at is None
    assert prs[0].first_reviewed_at is None


def test_search_open_only_skips_reviews_fetch(httpx_mock: HTTPXMock) -> None:
    """Open PRs have no merge date, so approved-to-merged is never computed;
    the reviews endpoint must not be called."""
    items = [_search_item(pr_id=1, number=10, title="Open PR", author="alice")]
    httpx_mock.add_response(
        url=re.compile(r".*search/issues.*"),
        json=_search_response(items, total_count=1),
    )
    httpx_mock.add_response(
        url="https://api.github.com/repos/org1/alpha/pulls/10",
        json=_pr_detail(
            pr_id=1, number=10, title="Open PR", author="alice", merged_at=None
        ),
    )

    search_merged_prs(
        token=SecretStr("tok"),
        start=None, end=None,
        authors=[], orgs=["org1"], repos=[],
        open_only=True,
    )

    review_calls = [
        r for r in httpx_mock.get_requests() if r.url.path.endswith("/reviews")
    ]
    assert review_calls == []


def test_search_open_only_not_approved_excludes_approved_prs(httpx_mock: HTTPXMock) -> None:
    """--not-approved keeps only open PRs with no approval; it must fetch reviews
    (which plain open-only skips) to determine approval state."""
    items = [
        _search_item(pr_id=1, number=11, title="Approved", author="alice"),
        _search_item(pr_id=2, number=22, title="Unapproved", author="alice"),
    ]
    httpx_mock.add_response(
        url=re.compile(r".*search/issues.*"),
        json=_search_response(items, total_count=2),
    )
    httpx_mock.add_response(
        url="https://api.github.com/repos/org1/alpha/pulls/11",
        json=_pr_detail(pr_id=1, number=11, title="Approved", author="alice", merged_at=None),
    )
    httpx_mock.add_response(
        url="https://api.github.com/repos/org1/alpha/pulls/11/reviews",
        json=[{"state": "APPROVED", "submitted_at": "2026-06-02T09:00:00Z"}],
    )
    httpx_mock.add_response(
        url="https://api.github.com/repos/org1/alpha/pulls/22",
        json=_pr_detail(pr_id=2, number=22, title="Unapproved", author="alice", merged_at=None),
    )
    httpx_mock.add_response(
        url="https://api.github.com/repos/org1/alpha/pulls/22/reviews",
        json=[{"state": "COMMENTED", "submitted_at": "2026-06-02T09:00:00Z"}],
    )

    prs = search_merged_prs(
        token=SecretStr("tok"),
        start=None, end=None,
        authors=[], orgs=["org1"], repos=[],
        open_only=True, not_approved=True,
    )

    assert [pr.title for pr in prs] == ["Unapproved"]
    # It was reviewed (COMMENTED), just never formally approved.
    assert prs[0].first_reviewed_at == datetime(2026, 6, 2, 9, 0, tzinfo=UTC)
