from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any

import httpx
from pydantic import SecretStr

GITHUB_API = "https://api.github.com"
SEARCH_RESULT_LIMIT = 1000  # GitHub Search API hard cap
PER_PAGE = 100
RATE_LIMIT_FLOOR = 5

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class PullRequest:
    id: int
    title: str
    repository: str
    author: str
    created_at: datetime
    merged_at: datetime | None
    comments: int
    review_comments: int
    url: str
    first_reviewed_at: datetime | None


def build_query(
    *,
    start: date | None,
    end: date | None,
    authors: list[str],
    orgs: list[str],
    repos: list[str],
    open_only: bool = False,
    merged_by: date | None = None,
) -> str:
    if not orgs and not repos:
        raise ValueError("search scope is required: provide at least one org or repo")
    if open_only:
        parts = ["is:pr", "is:open"]
    else:
        assert start is not None and end is not None  # required in merged mode
        assert merged_by is not None  # required in merged mode
        # start bounds PR creation ("pr open date"); merged_by caps merge date so
        # only PRs actually merged by END_DATE are included. created:start..end is
        # a search-side range used to bisect large result sets — every matching PR
        # already satisfies created <= merged <= merged_by, so it never excludes
        # a PR that merged_by alone wouldn't already exclude.
        parts = [
            "is:pr", "is:merged",
            f"created:{start.isoformat()}..{end.isoformat()}",
            f"merged:<={merged_by.isoformat()}",
        ]
    parts.extend(f"author:{u}" for u in authors)
    parts.extend(f"org:{o}" for o in orgs)
    parts.extend(f"repo:{r}" for r in repos)
    return " ".join(parts)


def _parse_dt(value: str) -> datetime:
    # GitHub timestamps end in "Z"; datetime.fromisoformat handles that on 3.11+
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def _maybe_sleep_for_rate_limit(response: httpx.Response) -> None:
    remaining = response.headers.get("X-RateLimit-Remaining")
    reset = response.headers.get("X-RateLimit-Reset")
    if remaining is None or reset is None:
        return
    try:
        if int(remaining) > RATE_LIMIT_FLOOR:
            return
        wait = max(0, int(reset) - int(time.time())) + 1
    except ValueError:
        return
    if wait > 0:
        log.warning("rate limit low (%s left); sleeping %ss until reset", remaining, wait)
        time.sleep(wait)


def _search_page(
    client: httpx.Client,
    *,
    query: str,
    page: int,
    headers: dict[str, str],
) -> tuple[list[dict[str, Any]], int]:
    response = client.get(
        "/search/issues",
        params={"q": query, "per_page": str(PER_PAGE), "page": str(page)},
        headers=headers,
    )
    response.raise_for_status()
    _maybe_sleep_for_rate_limit(response)
    body = response.json()
    return body.get("items", []), int(body.get("total_count", 0))


def _paginate(
    client: httpx.Client,
    *,
    query: str,
    first_items: list[dict[str, Any]],
    total: int,
    headers: dict[str, str],
) -> list[dict[str, Any]]:
    """Collect pages for a query, starting from its already-fetched first page,
    stopping at total or the API's hard result cap (whichever comes first)."""
    items = list(first_items)
    page = 1
    while len(items) < total and len(items) < SEARCH_RESULT_LIMIT:
        page += 1
        next_items, _ = _search_page(client, query=query, page=page, headers=headers)
        if not next_items:
            break
        items.extend(next_items)
    return items


def _fetch_open(
    client: httpx.Client,
    *,
    authors: list[str],
    orgs: list[str],
    repos: list[str],
    headers: dict[str, str],
) -> list[dict[str, Any]]:
    """Fetch all currently-open PRs for the scope. No date window means no
    bisection is possible, so an overflowing result set is truncated to the cap."""
    query = build_query(
        start=None, end=None, authors=authors, orgs=orgs, repos=repos, open_only=True
    )
    first_items, total = _search_page(client, query=query, page=1, headers=headers)
    if total > SEARCH_RESULT_LIMIT:
        log.warning(
            "open PRs total %d > %d; results will be truncated to the API cap",
            total, SEARCH_RESULT_LIMIT,
        )
    return _paginate(client, query=query, first_items=first_items, total=total, headers=headers)


def _fetch_window(
    client: httpx.Client,
    *,
    start: date,
    end: date,
    merged_by: date,
    authors: list[str],
    orgs: list[str],
    repos: list[str],
    headers: dict[str, str],
) -> list[dict[str, Any]]:
    """Recursively fetch a creation-date window (capped by merged_by), bisecting
    the creation range if total_count exceeds the API cap. merged_by stays fixed
    across recursion — only the created-date sub-range narrows."""
    query = build_query(
        start=start, end=end, merged_by=merged_by, authors=authors, orgs=orgs, repos=repos
    )
    first_items, total = _search_page(client, query=query, page=1, headers=headers)

    if total > SEARCH_RESULT_LIMIT:
        if start < end:
            delta = (end - start).days
            mid = start + timedelta(days=delta // 2)
            log.info(
                "window %s..%s yields %d > %d; bisecting at %s",
                start, end, total, SEARCH_RESULT_LIMIT, mid,
            )
            left = _fetch_window(
                client, start=start, end=mid, merged_by=merged_by,
                authors=authors, orgs=orgs, repos=repos, headers=headers,
            )
            right = _fetch_window(
                client, start=mid + timedelta(days=1), end=end, merged_by=merged_by,
                authors=authors, orgs=orgs, repos=repos, headers=headers,
            )
            return left + right
        # Single-day window can't be bisected further; results will be truncated
        # to the API's hard cap. Surface this loudly so the user can narrow scope.
        log.warning(
            "single day %s yields %d > %d; results will be truncated to the API cap",
            start, total, SEARCH_RESULT_LIMIT,
        )

    return _paginate(client, query=query, first_items=first_items, total=total, headers=headers)


def _fetch_pr_reviews(
    client: httpx.Client, detail: dict[str, Any], headers: dict[str, str]
) -> list[dict[str, Any]]:
    repo = detail["base"]["repo"]["full_name"]
    number = detail["number"]
    response = client.get(f"/repos/{repo}/pulls/{number}/reviews", headers=headers)
    response.raise_for_status()
    _maybe_sleep_for_rate_limit(response)
    return response.json()


def _earliest_approval(reviews: list[dict[str, Any]]) -> datetime | None:
    approvals = [_parse_dt(r["submitted_at"]) for r in reviews if r.get("state") == "APPROVED"]
    return min(approvals) if approvals else None


def _earliest_review(reviews: list[dict[str, Any]]) -> datetime | None:
    # PENDING reviews are unsubmitted drafts and carry no submitted_at.
    timestamps = [_parse_dt(r["submitted_at"]) for r in reviews if r.get("submitted_at")]
    return min(timestamps) if timestamps else None


def _fetch_pr_detail(
    client: httpx.Client, search_item: dict[str, Any], headers: dict[str, str]
) -> dict[str, Any]:
    pr_url = search_item["pull_request"]["url"]
    path = pr_url[len(GITHUB_API):] if pr_url.startswith(GITHUB_API) else pr_url
    response = client.get(path, headers=headers)
    response.raise_for_status()
    _maybe_sleep_for_rate_limit(response)
    return response.json()


def _to_pull_request(detail: dict[str, Any], first_reviewed_at: datetime | None) -> PullRequest:
    return PullRequest(
        id=int(detail["id"]),
        title=detail["title"],
        repository=detail["base"]["repo"]["full_name"],
        author=detail["user"]["login"],
        created_at=_parse_dt(detail["created_at"]),
        merged_at=_parse_dt(detail["merged_at"]) if detail.get("merged_at") else None,
        comments=int(detail.get("comments", 0)),
        review_comments=int(detail.get("review_comments", 0)),
        url=detail["html_url"],
        first_reviewed_at=first_reviewed_at,
    )


def search_merged_prs(
    *,
    token: SecretStr,
    start: date | None,
    end: date | None,
    authors: list[str],
    orgs: list[str],
    repos: list[str],
    open_only: bool = False,
    not_approved: bool = False,
    client: httpx.Client | None = None,
) -> list[PullRequest]:
    headers = {
        "Authorization": f"Bearer {token.get_secret_value()}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "github-scripts",
    }
    owns_client = client is None
    client = client or httpx.Client(base_url=GITHUB_API, timeout=30.0)
    try:
        if open_only:
            items = _fetch_open(
                client,
                authors=authors, orgs=orgs, repos=repos,
                headers=headers,
            )
        else:
            assert start is not None and end is not None  # required in merged mode
            items = _fetch_window(
                client,
                start=start, end=end, merged_by=end,
                authors=authors, orgs=orgs, repos=repos,
                headers=headers,
            )

        seen: dict[int, PullRequest] = {}
        for item in items:
            item_id = int(item["id"])
            if item_id in seen:
                continue
            detail = _fetch_pr_detail(client, item, headers)
            # Open PRs have no merge date, so approved-to-merged is never computed;
            # skip the reviews round-trip unless --not-approved needs approval state.
            needs_reviews = not open_only or not_approved
            reviews = _fetch_pr_reviews(client, detail, headers) if needs_reviews else []
            if not_approved and _earliest_approval(reviews) is not None:
                continue  # --not-approved: drop open PRs that already have an approval
            seen[item_id] = _to_pull_request(detail, _earliest_review(reviews))
        return list(seen.values())
    finally:
        if owns_client:
            client.close()
