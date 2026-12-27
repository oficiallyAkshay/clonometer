"""Tests for clonometer: the fetch, the ledger merge, the numbers file, and the CLI.

Nothing here opens a socket. ``urllib.request.urlopen`` is replaced with a
stand-in that serves a queue of canned answers, one per call, in the order
the module would make them (traffic first, then the previous ledger), and
records every request so tests can assert on the URL and the headers without
asking GitHub anything.

clonometer publishes numbers, not a badge: there is no label, message,
colour or shields endpoint document here, only a small JSON file a consumer
points their own dynamic badge at.
"""

from __future__ import annotations

import base64
import http.client
import http.server
import io
import json
import threading
import urllib.error
import urllib.request
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Self

import pytest

import clonometer

if TYPE_CHECKING:
    from pathlib import Path

REPO = "oficiallyAkshay/clonometer"
TODAY = "2026-09-17"
NOW = datetime(2026, 9, 17, 3, 17, 42, tzinfo=UTC)


class FakeResponse(io.BytesIO):
    """Enough of an http response for ``json.load`` inside a ``with``."""

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *_exc: object) -> None:
        self.close()


@pytest.fixture
def fake_http(monkeypatch: pytest.MonkeyPatch):
    """Install a urlopen stand-in fed by a queue, and record what it saw.

    Each queued item is served to the next call: a dict or list becomes a
    JSON 200, bytes becomes a raw (possibly non-JSON) 200, and an exception
    is raised as-is, the same shape ``urllib.request.urlopen`` itself would
    raise for a connection failure or a non-2xx status.
    """
    seen: list[urllib.request.Request] = []
    queue: list[object] = []

    def fake_urlopen(request: urllib.request.Request):
        seen.append(request)
        result = queue.pop(0)
        if isinstance(result, Exception):
            raise result
        if isinstance(result, (bytes, bytearray)):
            return FakeResponse(bytes(result))
        return FakeResponse(json.dumps(result).encode("utf-8"))

    monkeypatch.setattr(clonometer, "_open", fake_urlopen)

    class Handle:
        def queue(self, *results: object) -> None:
            queue.extend(results)

        @property
        def requests(self) -> list[urllib.request.Request]:
            return seen

    return Handle()


@pytest.fixture
def token_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(clonometer.TOKEN_ENV, "a-fine-grained-token")
    monkeypatch.delenv(clonometer.FALLBACK_TOKEN_ENV, raising=False)
    monkeypatch.delenv(clonometer.API_ROOT_ENV, raising=False)


@pytest.fixture
def frozen_today(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(clonometer, "today_utc", lambda: TODAY)
    monkeypatch.setattr(clonometer, "now_utc", lambda: NOW)


def traffic_payload(
    metric: str,
    rows: list[tuple[str, int, int]],
    *,
    count: int | None = None,
    uniques: int | None = None,
) -> dict:
    """A traffic response shaped the way GitHub shapes it, for either metric."""
    entries = [{"timestamp": f"{date}T00:00:00Z", "count": c, "uniques": u} for date, c, u in rows]
    return {
        "count": count if count is not None else sum(c for _, c, _ in rows),
        "uniques": uniques if uniques is not None else sum(u for _, _, u in rows),
        metric: entries,
    }


def contents_response(ledger: dict) -> dict:
    """A GitHub contents API response wrapping a ledger as base64 content."""
    encoded = base64.b64encode(json.dumps(ledger).encode("utf-8")).decode("ascii")
    return {"content": encoded, "encoding": "base64"}


def ledger(days: dict, *, since: str = TODAY, repo: str = REPO) -> dict:
    return {"schema": 1, "repo": repo, "since": since, "days": days}


def http_error(status: int) -> urllib.error.HTTPError:
    return urllib.error.HTTPError("https://api.github.com/x", status, "error", {}, None)


# --------------------------------------------------------------------------
# merge
# --------------------------------------------------------------------------


def test_merge_appends_a_day_that_was_not_in_the_ledger() -> None:
    result = clonometer.merge(
        ledger({"2026-09-15": {"count": 3, "uniques": 2}}),
        [{"timestamp": "2026-09-16T00:00:00Z", "count": 5, "uniques": 4}],
    )
    assert result["days"] == {
        "2026-09-15": {"count": 3, "uniques": 2},
        "2026-09-16": {"count": 5, "uniques": 4},
    }


def test_merge_keeps_the_existing_day_when_it_is_already_the_larger_sample() -> None:
    result = clonometer.merge(
        ledger({"2026-09-15": {"count": 10, "uniques": 8}}),
        [{"timestamp": "2026-09-15T00:00:00Z", "count": 4, "uniques": 3}],
    )
    assert result["days"]["2026-09-15"] == {"count": 10, "uniques": 8}


def test_merge_replaces_a_partial_newest_day_with_a_larger_sample() -> None:
    """A day sampled mid-window is partial; a later run sees it grow."""
    result = clonometer.merge(
        ledger({"2026-09-17": {"count": 2, "uniques": 2}}),
        [{"timestamp": "2026-09-17T00:00:00Z", "count": 9, "uniques": 6}],
    )
    assert result["days"]["2026-09-17"] == {"count": 9, "uniques": 6}


def test_merge_never_removes_a_day_that_falls_out_of_the_current_sample() -> None:
    result = clonometer.merge(
        ledger({"2026-08-01": {"count": 1, "uniques": 1}}),
        [{"timestamp": "2026-09-17T00:00:00Z", "count": 2, "uniques": 2}],
    )
    assert "2026-08-01" in result["days"]
    assert result["days"]["2026-08-01"] == {"count": 1, "uniques": 1}


def test_merge_preserves_since_and_repo_from_the_previous_ledger() -> None:
    result = clonometer.merge(ledger({}, since="2026-01-01", repo=REPO), [])
    assert result["since"] == "2026-01-01"
    assert result["repo"] == REPO


def test_merge_skips_a_row_with_no_timestamp() -> None:
    result = clonometer.merge(ledger({}), [{"count": 5, "uniques": 1}])
    assert result["days"] == {}


# --------------------------------------------------------------------------
# lifetime and short
# --------------------------------------------------------------------------


def test_lifetime_is_the_sum_of_every_days_count_not_uniques() -> None:
    total = clonometer.lifetime(
        ledger(
            {
                "2026-09-15": {"count": 3, "uniques": 100},
                "2026-09-16": {"count": 7, "uniques": 100},
            }
        )
    )
    assert total == 10


@pytest.mark.parametrize(
    ("n", "expected"),
    [
        (999, "999"),
        (1000, "1,000"),
        (9999, "9,999"),
        (10000, "10k"),
        (12345, "12.3k"),
        (1234567, "1.2M"),
        (1000000, "1M"),
    ],
)
def test_short_formats_across_every_magnitude(n: int, expected: str) -> None:
    assert clonometer.short(n) == expected


# --------------------------------------------------------------------------
# guard
# --------------------------------------------------------------------------


def test_guard_allows_a_total_that_grew_or_held_steady() -> None:
    clonometer.guard(100, 50)
    clonometer.guard(50, 50)


def test_guard_refuses_a_total_that_shrank() -> None:
    with pytest.raises(clonometer.ClonometerError, match="smaller than the previous total"):
        clonometer.guard(40, 50)


# --------------------------------------------------------------------------
# numbers
# --------------------------------------------------------------------------


def test_numbers_matches_the_contract_shape_exactly() -> None:
    document = clonometer.numbers(
        REPO,
        "clones",
        since=TODAY,
        updated="2026-10-01",
        window_count=123,
        window_uniques=45,
        total=50123,
        last7=61,
    )
    assert document == {
        "schema": 1,
        "repo": REPO,
        "metric": "clones",
        "since": TODAY,
        "updated": "2026-10-01",
        "window": {"days": 14, "count": 123, "uniques": 45},
        "last7": 61,
        "last7_short": "61",
        "total": 50123,
        "total_short": "50.1k",
        "window_short": "123",
        "badge": "61 (7d) " + chr(0x2022) + " 50.1k (all-time)",
    }


def test_numbers_short_forms_use_the_same_rules_as_short() -> None:
    document = clonometer.numbers(
        REPO,
        "views",
        since=TODAY,
        updated=TODAY,
        window_count=10000,
        window_uniques=1,
        total=999,
        last7=12345,
    )
    assert document["window_short"] == "10k"
    assert document["total_short"] == "999"
    assert document["last7_short"] == "12.3k"
    assert document["badge"] == "12.3k (7d) " + chr(0x2022) + " 999 (all-time)"


def test_recent_sums_counts_over_the_last_seven_days_ending_on_updated() -> None:
    """Seven calendar days inclusive of the end day; older rows and future rows are out."""
    days = {
        "2026-09-10": {"count": 100, "uniques": 1},
        "2026-09-11": {"count": 1, "uniques": 1},
        "2026-09-14": {"count": 2, "uniques": 1},
        "2026-09-17": {"count": 4, "uniques": 1},
        "2026-09-18": {"count": 1000, "uniques": 1},
    }
    assert clonometer.recent(ledger(days), "2026-09-17", 7) == 7
    assert clonometer.recent(ledger(days), "2026-09-17", 1) == 4
    assert clonometer.recent(ledger({}), "2026-09-17", 7) == 0


# --------------------------------------------------------------------------
# parse_metrics
# --------------------------------------------------------------------------


def test_parse_metrics_accepts_clones_alone() -> None:
    assert clonometer.parse_metrics("clones") == ["clones"]


def test_parse_metrics_accepts_clones_and_views() -> None:
    assert clonometer.parse_metrics("clones,views") == ["clones", "views"]


@pytest.mark.parametrize("value", ["views", "clones, views", "views,clones", "", "clones,clones"])
def test_parse_metrics_refuses_anything_else(value: str) -> None:
    with pytest.raises(clonometer.ClonometerError, match="--metrics"):
        clonometer.parse_metrics(value)


# --------------------------------------------------------------------------
# fetch_traffic
# --------------------------------------------------------------------------


def test_fetch_traffic_asks_the_clones_endpoint_for_daily_rows(fake_http) -> None:
    fake_http.queue(traffic_payload("clones", [("2026-09-17", 5, 3)]))
    payload = clonometer.fetch_traffic(clonometer.DEFAULT_API_ROOT, REPO, "a-token", "clones")
    assert payload["count"] == 5
    request = fake_http.requests[0]
    assert request.full_url == f"{clonometer.DEFAULT_API_ROOT}/repos/{REPO}/traffic/clones?per=day"


def test_fetch_traffic_asks_the_views_endpoint_and_reads_the_views_key(fake_http) -> None:
    fake_http.queue(traffic_payload("views", [("2026-09-17", 8, 6)]))
    payload = clonometer.fetch_traffic(clonometer.DEFAULT_API_ROOT, REPO, "a-token", "views")
    request = fake_http.requests[0]
    assert request.full_url == f"{clonometer.DEFAULT_API_ROOT}/repos/{REPO}/traffic/views?per=day"
    assert payload["views"][0]["count"] == 8


def test_fetch_traffic_sends_the_required_headers(fake_http) -> None:
    fake_http.queue(traffic_payload("clones", []))
    clonometer.fetch_traffic(clonometer.DEFAULT_API_ROOT, REPO, "a-fine-grained-token", "clones")
    request = fake_http.requests[0]
    assert request.get_header("Accept") == "application/vnd.github+json"
    assert request.get_header("Authorization") == "Bearer a-fine-grained-token"
    assert request.get_header("X-github-api-version") == "2022-11-28"
    assert request.get_header("User-agent") == "clonometer"


@pytest.mark.parametrize("status", [403, 404])
def test_fetch_traffic_names_administration_read_on_403_or_404(fake_http, status: int) -> None:
    fake_http.queue(http_error(status))
    with pytest.raises(clonometer.ClonometerError, match="Administration read"):
        clonometer.fetch_traffic(clonometer.DEFAULT_API_ROOT, REPO, "a-token", "clones")


def test_fetch_traffic_refuses_other_http_statuses_without_naming_a_permission(fake_http) -> None:
    fake_http.queue(http_error(500))
    with pytest.raises(clonometer.ClonometerError) as excinfo:
        clonometer.fetch_traffic(clonometer.DEFAULT_API_ROOT, REPO, "a-token", "clones")
    assert "Administration read" not in str(excinfo.value)
    assert "500" in str(excinfo.value)


def test_fetch_traffic_refuses_an_unreachable_host(fake_http) -> None:
    fake_http.queue(urllib.error.URLError("name resolution failed"))
    with pytest.raises(clonometer.ClonometerError, match="could not be reached"):
        clonometer.fetch_traffic(clonometer.DEFAULT_API_ROOT, REPO, "a-token", "clones")


class _BrokenBodyResponse:
    """A response whose headers arrived, but whose body never does."""

    def __init__(self, error: Exception) -> None:
        self._error = error

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *_exc: object) -> None:
        return None

    def read(self) -> bytes:
        raise self._error


@pytest.mark.parametrize(
    "error",
    [TimeoutError("timed out"), http.client.IncompleteRead(b""), OSError("connection reset")],
    ids=["timeout_after_headers", "incomplete_read", "connection_reset"],
)
def test_a_connection_that_drops_while_reading_the_body_is_refused_with_the_url(
    monkeypatch: pytest.MonkeyPatch, error: Exception
) -> None:
    """Headers can arrive and the body can still fail: a timeout here is an OSError too."""
    monkeypatch.setattr(clonometer, "_open", lambda _request: _BrokenBodyResponse(error))
    url = f"{clonometer.DEFAULT_API_ROOT}/repos/{REPO}/traffic/clones?per=day"
    with pytest.raises(clonometer.ClonometerError, match="could not be read") as excinfo:
        clonometer._request(url, "a-token")
    assert url in str(excinfo.value)


def test_a_body_read_failure_is_one_line_not_a_traceback(
    monkeypatch: pytest.MonkeyPatch, token_env, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(
        clonometer, "_open", lambda _request: _BrokenBodyResponse(TimeoutError("timed out"))
    )
    assert clonometer.main([REPO]) == 1
    err = capsys.readouterr().err
    assert err.count("\n") == 1 and "could not be read" in err


def test_fetch_traffic_refuses_a_body_that_is_not_json(fake_http) -> None:
    fake_http.queue(b"<html>upstream said no</html>")
    with pytest.raises(clonometer.ClonometerError, match="did not answer with JSON"):
        clonometer.fetch_traffic(clonometer.DEFAULT_API_ROOT, REPO, "a-token", "clones")


def test_fetch_traffic_refuses_a_body_that_is_not_an_object(fake_http) -> None:
    fake_http.queue([{"count": 1}])
    with pytest.raises(clonometer.ClonometerError, match="something other than an object"):
        clonometer.fetch_traffic(clonometer.DEFAULT_API_ROOT, REPO, "a-token", "clones")


def test_fetch_traffic_refuses_rows_that_are_not_a_list(fake_http) -> None:
    payload = traffic_payload("clones", [])
    payload["clones"] = {"2026-09-17": {"count": 5, "uniques": 3}}
    fake_http.queue(payload)
    with pytest.raises(clonometer.ClonometerError, match="something other than"):
        clonometer.fetch_traffic(clonometer.DEFAULT_API_ROOT, REPO, "a-token", "clones")


# --------------------------------------------------------------------------
# read_ledger
# --------------------------------------------------------------------------


def test_read_ledger_decodes_the_base64_content(fake_http) -> None:
    stored = ledger({"2026-09-16": {"count": 4, "uniques": 3}}, since="2026-09-01")
    fake_http.queue(contents_response(stored))
    result = clonometer.read_ledger(
        clonometer.DEFAULT_API_ROOT, REPO, "badges", "a-token", "clones-ledger.json", TODAY
    )
    assert result == stored
    request = fake_http.requests[0]
    assert request.full_url == (
        f"{clonometer.DEFAULT_API_ROOT}/repos/{REPO}/contents/clones-ledger.json?ref=badges"
    )


def test_read_ledger_on_404_starts_an_empty_ledger_with_todays_since(fake_http) -> None:
    fake_http.queue(http_error(404), http_error(404))
    result = clonometer.read_ledger(
        clonometer.DEFAULT_API_ROOT, REPO, "badges", "a-token", "clones-ledger.json", TODAY
    )
    assert result == {"schema": 1, "repo": REPO, "since": TODAY, "days": {}}


def test_read_ledger_refuses_a_non_404_status(fake_http) -> None:
    fake_http.queue(http_error(500))
    with pytest.raises(clonometer.ClonometerError, match="500"):
        clonometer.read_ledger(
            clonometer.DEFAULT_API_ROOT, REPO, "badges", "a-token", "clones-ledger.json", TODAY
        )


def test_read_ledger_refuses_a_response_with_no_content_field(fake_http) -> None:
    fake_http.queue({"type": "file"})
    with pytest.raises(clonometer.ClonometerError, match="content"):
        clonometer.read_ledger(
            clonometer.DEFAULT_API_ROOT, REPO, "badges", "a-token", "clones-ledger.json", TODAY
        )


def test_read_ledger_refuses_content_that_is_not_valid_json(fake_http) -> None:
    encoded = base64.b64encode(b"not json at all").decode("ascii")
    fake_http.queue({"content": encoded})
    with pytest.raises(clonometer.ClonometerError, match="not valid JSON"):
        clonometer.read_ledger(
            clonometer.DEFAULT_API_ROOT, REPO, "badges", "a-token", "clones-ledger.json", TODAY
        )


def test_read_ledger_refuses_the_wrong_schema_version(fake_http) -> None:
    bad = {"schema": 2, "repo": REPO, "since": TODAY, "days": {}}
    fake_http.queue(contents_response(bad))
    with pytest.raises(clonometer.ClonometerError, match="not a ledger"):
        clonometer.read_ledger(
            clonometer.DEFAULT_API_ROOT, REPO, "badges", "a-token", "clones-ledger.json", TODAY
        )


def test_read_ledger_refuses_days_that_is_not_a_dict(fake_http) -> None:
    bad = {"schema": 1, "repo": REPO, "since": TODAY, "days": []}
    fake_http.queue(contents_response(bad))
    with pytest.raises(clonometer.ClonometerError, match="not a ledger"):
        clonometer.read_ledger(
            clonometer.DEFAULT_API_ROOT, REPO, "badges", "a-token", "clones-ledger.json", TODAY
        )


@pytest.mark.parametrize(
    "day_value",
    [None, [], {"count": "x"}, {"count": "5"}, {"count": -1}, {"uniques": -2}],
    ids=["null", "list", "non_numeric_count", "text_count", "negative_count", "negative_uniques"],
)
def test_read_ledger_refuses_a_day_value_that_does_not_pass_the_count_check(
    fake_http, day_value: object
) -> None:
    bad = {"schema": 1, "repo": REPO, "since": TODAY, "days": {"2026-09-17": day_value}}
    fake_http.queue(contents_response(bad))
    with pytest.raises(clonometer.ClonometerError, match="not a ledger"):
        clonometer.read_ledger(
            clonometer.DEFAULT_API_ROOT, REPO, "badges", "a-token", "clones-ledger.json", TODAY
        )


def test_read_ledger_percent_encodes_a_branch_with_special_characters(fake_http) -> None:
    fake_http.queue(http_error(404), http_error(404))
    clonometer.read_ledger(
        clonometer.DEFAULT_API_ROOT, REPO, "a#b?c", "a-token", "clones-ledger.json", TODAY
    )
    request = fake_http.requests[0]
    assert request.full_url == (
        f"{clonometer.DEFAULT_API_ROOT}/repos/{REPO}/contents/clones-ledger.json?ref=a%23b%3Fc"
    )


def test_read_ledger_on_404_checks_whether_the_branch_exists(fake_http) -> None:
    """A missing file alone is not enough to start fresh; the branch is checked too."""
    fake_http.queue(http_error(404), http_error(404))
    clonometer.read_ledger(
        clonometer.DEFAULT_API_ROOT, REPO, "badges", "a-token", "clones-ledger.json", TODAY
    )
    assert len(fake_http.requests) == 2
    assert fake_http.requests[1].full_url == (
        f"{clonometer.DEFAULT_API_ROOT}/repos/{REPO}/branches/badges"
    )


# --------------------------------------------------------------------------
# read_ledger: silent ledger loss becomes a refusal
# --------------------------------------------------------------------------


def test_read_ledger_refuses_when_the_branch_exists_but_the_file_is_missing(fake_http) -> None:
    """The exact scenario that lost the lifetime total twice on 2026-09-20: another
    workflow force-pushed an orphan badges branch, so the branch is there but the
    ledger file on it is not."""
    fake_http.queue(http_error(404), {"name": "badges"})
    with pytest.raises(clonometer.ClonometerError) as excinfo:
        clonometer.read_ledger(
            clonometer.DEFAULT_API_ROOT, REPO, "badges", "a-token", "clones-ledger.json", TODAY
        )
    message = str(excinfo.value)
    assert "badges branch exists" in message
    assert "clones-ledger.json is missing" in message
    assert "force-pushed" in message
    assert 'allow-restart to "true"' in message


def test_read_ledger_refuses_the_same_way_for_a_views_ledger(fake_http) -> None:
    fake_http.queue(http_error(404), {"name": "badges"})
    with pytest.raises(clonometer.ClonometerError, match=r"views-ledger\.json is missing"):
        clonometer.read_ledger(
            clonometer.DEFAULT_API_ROOT, REPO, "badges", "a-token", "views-ledger.json", TODAY
        )


def test_read_ledger_refuses_when_the_published_file_cannot_be_checked(fake_http) -> None:
    fake_http.queue(http_error(404), {"name": "badges"}, http_error(500))
    with pytest.raises(clonometer.ClonometerError, match=r"views\.json .* HTTP 500"):
        clonometer.read_ledger(
            clonometer.DEFAULT_API_ROOT,
            REPO,
            "badges",
            "a-token",
            "views-ledger.json",
            TODAY,
            never_published="views.json",
        )


def test_read_ledger_with_allow_restart_skips_the_branch_check_and_starts_fresh(
    fake_http,
) -> None:
    """allow_restart is the escape hatch: it never even asks whether the branch exists."""
    fake_http.queue(http_error(404))
    result = clonometer.read_ledger(
        clonometer.DEFAULT_API_ROOT,
        REPO,
        "badges",
        "a-token",
        "clones-ledger.json",
        TODAY,
        allow_restart=True,
    )
    assert result == {"schema": 1, "repo": REPO, "since": TODAY, "days": {}}
    assert len(fake_http.requests) == 1


def test_read_ledger_when_the_branch_never_existed_starts_fresh_as_the_first_run_does(
    fake_http,
) -> None:
    """Branch never created: the first-run behaviour from before this change is unchanged."""
    fake_http.queue(http_error(404), http_error(404))
    result = clonometer.read_ledger(
        clonometer.DEFAULT_API_ROOT, REPO, "badges", "a-token", "clones-ledger.json", TODAY
    )
    assert result == {"schema": 1, "repo": REPO, "since": TODAY, "days": {}}


def test_branch_exists_is_true_on_200_and_false_on_404(fake_http) -> None:
    fake_http.queue({"name": "badges"})
    assert clonometer.branch_exists(clonometer.DEFAULT_API_ROOT, REPO, "badges", "a-token") is True
    fake_http.queue(http_error(404))
    assert clonometer.branch_exists(clonometer.DEFAULT_API_ROOT, REPO, "badges", "a-token") is False


def test_branch_exists_percent_encodes_the_branch(fake_http) -> None:
    fake_http.queue(http_error(404))
    clonometer.branch_exists(clonometer.DEFAULT_API_ROOT, REPO, "a#b?c", "a-token")
    assert fake_http.requests[0].full_url == (
        f"{clonometer.DEFAULT_API_ROOT}/repos/{REPO}/branches/a%23b%3Fc"
    )


def test_read_ledger_names_contents_read_when_the_published_file_check_answers_403(
    fake_http,
) -> None:
    fake_http.queue(http_error(404), {"name": "badges"}, http_error(403))
    with pytest.raises(clonometer.ClonometerError, match=r"views\.json .* HTTP 403.*Contents read"):
        clonometer.read_ledger(
            clonometer.DEFAULT_API_ROOT,
            REPO,
            "badges",
            "a-token",
            "views-ledger.json",
            TODAY,
            never_published="views.json",
        )


def test_branch_exists_refuses_a_non_404_status_naming_contents_read(fake_http) -> None:
    fake_http.queue(http_error(403))
    with pytest.raises(clonometer.ClonometerError, match="Contents read"):
        clonometer.branch_exists(clonometer.DEFAULT_API_ROOT, REPO, "badges", "a-token")


# --------------------------------------------------------------------------
# CLI: read-only mode
# --------------------------------------------------------------------------


def test_cli_read_only_prints_the_window_and_lifetime_and_writes_nothing(
    fake_http,
    token_env,
    frozen_today,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    fake_http.queue(
        traffic_payload("clones", [("2026-09-17", 100, 40)], count=100),
        contents_response(ledger({"2026-09-16": {"count": 50023, "uniques": 1}}, since=TODAY)),
    )
    monkeypatch.setattr(
        clonometer,
        "write",
        lambda *_a, **_k: (_ for _ in ()).throw(
            AssertionError("write must not be called in read-only mode")
        ),
    )
    assert clonometer.main([REPO]) == 0
    out = capsys.readouterr().out.strip()
    assert (
        out == f"clones: 50.1k (7d) {chr(0x2022)} 50.1k (all-time), 100 in the last 14 days, "
        "since 2026-09-16"
    )


def test_cli_read_only_never_calls_write_even_on_success(fake_http, token_env, monkeypatch) -> None:
    calls: list[object] = []
    monkeypatch.setattr(clonometer, "write", lambda *_a, **_k: calls.append(_a))
    fake_http.queue(
        traffic_payload("clones", [("2026-09-17", 1, 1)]),
        http_error(404),
        http_error(404),
    )
    assert clonometer.main([REPO]) == 0
    assert calls == []


# --------------------------------------------------------------------------
# CLI: write mode
# --------------------------------------------------------------------------


def test_cli_write_mode_writes_exactly_the_expected_files_for_clones_only(
    fake_http, token_env, frozen_today, tmp_path: Path
) -> None:
    fake_http.queue(
        traffic_payload("clones", [("2026-09-17", 12, 9)], count=12, uniques=9),
        http_error(404),
        http_error(404),
    )
    out_dir = tmp_path / "out"
    assert clonometer.main([REPO, "--write", str(out_dir)]) == 0
    assert sorted(p.name for p in out_dir.iterdir()) == ["clones-ledger.json", "clones.json"]

    raw_numbers = (out_dir / "clones.json").read_text(encoding="utf-8")
    assert raw_numbers.endswith("\n")
    numbers_doc = json.loads(raw_numbers)
    assert numbers_doc == {
        "schema": 1,
        "repo": REPO,
        "metric": "clones",
        "since": TODAY,
        "updated": TODAY,
        "window": {"days": 14, "count": 12, "uniques": 9},
        "last7": 12,
        "last7_short": "12",
        "total": 12,
        "total_short": "12",
        "window_short": "12",
        "badge": "12 (7d) " + chr(0x2022) + " 12 (all-time)",
    }
    # sort_keys=True, so the file's own top-level key order is alphabetical.
    assert list(numbers_doc.keys()) == [
        "badge",
        "last7",
        "last7_short",
        "metric",
        "repo",
        "schema",
        "since",
        "total",
        "total_short",
        "updated",
        "window",
        "window_short",
    ]

    raw_ledger = (out_dir / "clones-ledger.json").read_text(encoding="utf-8")
    assert raw_ledger.endswith("\n")
    assert list(json.loads(raw_ledger).keys()) == ["days", "last_run", "repo", "schema", "since"]
    ledger_doc = json.loads(raw_ledger)
    assert ledger_doc == {
        "schema": 1,
        "repo": REPO,
        "since": TODAY,
        "last_run": "2026-09-17T03:17:42Z",
        "days": {"2026-09-17": {"count": 12, "uniques": 9}},
    }


def test_cli_write_mode_appends_the_summary_table_from_the_numbers_files_it_wrote(
    fake_http, token_env, frozen_today, tmp_path: Path, monkeypatch
) -> None:
    fake_http.queue(
        traffic_payload("clones", [("2026-09-17", 2787, 9)], count=2787, uniques=9),
        http_error(404),
        http_error(404),
    )
    summary = tmp_path / "summary.md"
    summary.write_text("earlier\n", encoding="utf-8")
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary))
    out_dir = tmp_path / "out"
    assert clonometer.main([REPO, "--write", str(out_dir)]) == 0
    doc = json.loads((out_dir / "clones.json").read_text(encoding="utf-8"))
    assert summary.read_text(encoding="utf-8") == (
        "earlier\n"
        "| Metric | Badge line | Last 14 days | Since |\n"
        "| --- | --- | --- | --- |\n"
        f"| clones | {doc['badge']} | 2,787 | {doc['since']} |\n"
    )


def test_cli_write_mode_skips_the_summary_when_the_variable_is_unset(
    fake_http, token_env, frozen_today, tmp_path: Path, monkeypatch
) -> None:
    fake_http.queue(
        traffic_payload("clones", [("2026-09-17", 5, 1)], count=5, uniques=1),
        http_error(404),
        http_error(404),
    )
    monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)
    assert clonometer.main([REPO, "--write", str(tmp_path / "out")]) == 0


def test_cli_write_mode_creates_a_nested_directory_that_does_not_exist_yet(
    fake_http, token_env, tmp_path: Path
) -> None:
    fake_http.queue(traffic_payload("clones", []), http_error(404), http_error(404))
    out_dir = tmp_path / "nested" / "numbers"
    assert clonometer.main([REPO, "--write", str(out_dir)]) == 0
    assert out_dir.is_dir()


def test_cli_write_mode_with_both_metrics_writes_four_files_and_shares_the_code_path(
    fake_http, token_env, frozen_today, tmp_path: Path
) -> None:
    """Views differs from clones only in endpoint, file names and the metric field."""
    fake_http.queue(
        traffic_payload("clones", [("2026-09-17", 3, 2)], count=3),
        http_error(404),
        http_error(404),
        traffic_payload("views", [("2026-09-17", 7, 5)], count=7),
        http_error(404),
        http_error(404),
    )
    out_dir = tmp_path / "out"
    assert clonometer.main([REPO, "--metrics", "clones,views", "--write", str(out_dir)]) == 0

    assert sorted(p.name for p in out_dir.iterdir()) == [
        "clones-ledger.json",
        "clones.json",
        "views-ledger.json",
        "views.json",
    ]
    urls = [request.full_url for request in fake_http.requests]
    assert urls[0].endswith("/traffic/clones?per=day")
    assert urls[3].endswith("/traffic/views?per=day")
    assert urls[1].endswith("/contents/clones-ledger.json?ref=badges")
    assert urls[4].endswith("/contents/views-ledger.json?ref=badges")
    assert urls[2].endswith("/branches/badges")
    assert urls[5].endswith("/branches/badges")

    clones_doc = json.loads((out_dir / "clones.json").read_text(encoding="utf-8"))
    views_doc = json.loads((out_dir / "views.json").read_text(encoding="utf-8"))
    assert clones_doc["metric"] == "clones"
    assert views_doc["metric"] == "views"
    assert clones_doc["window"]["count"] == 3
    assert views_doc["window"]["count"] == 7


def test_cli_write_mode_takes_the_window_uniques_from_the_payload_not_the_ledger(
    fake_http, token_env, frozen_today, tmp_path: Path
) -> None:
    fake_http.queue(
        traffic_payload("clones", [("2026-09-17", 5, 1)], count=5, uniques=99),
        http_error(404),
        http_error(404),
    )
    out_dir = tmp_path / "out"
    assert clonometer.main([REPO, "--write", str(out_dir)]) == 0
    document = json.loads((out_dir / "clones.json").read_text(encoding="utf-8"))
    assert document["window"] == {"days": 14, "count": 5, "uniques": 99}


def test_cli_write_mode_total_is_the_lifetime_sum_from_the_merged_ledger_not_the_window(
    fake_http, token_env, frozen_today, tmp_path: Path
) -> None:
    fake_http.queue(
        traffic_payload("clones", [("2026-09-17", 5, 1)], count=5),
        contents_response(
            ledger({"2026-09-01": {"count": 50000, "uniques": 1}}, since="2026-09-01")
        ),
    )
    out_dir = tmp_path / "out"
    assert clonometer.main([REPO, "--write", str(out_dir)]) == 0
    document = json.loads((out_dir / "clones.json").read_text(encoding="utf-8"))
    assert document["total"] == 50005
    assert document["total_short"] == "50k"
    assert document["window"]["count"] == 5
    assert document["since"] == "2026-09-01"


# --------------------------------------------------------------------------
# CLI: failure paths write nothing and stop before or without a full run
# --------------------------------------------------------------------------


@pytest.mark.parametrize("value", ["views", "clones;views"])
def test_cli_refuses_a_bad_metrics_value_before_any_request(
    fake_http, token_env, tmp_path: Path, value: str
) -> None:
    out_dir = tmp_path / "out"
    args = [REPO, "--metrics", value, "--write", str(out_dir)]
    assert clonometer.main(args) == 1
    assert fake_http.requests == []
    assert not out_dir.exists()


def test_cli_refuses_a_missing_token_before_any_request(
    fake_http, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.delenv(clonometer.TOKEN_ENV, raising=False)
    monkeypatch.delenv(clonometer.FALLBACK_TOKEN_ENV, raising=False)
    out_dir = tmp_path / "out"
    assert clonometer.main([REPO, "--write", str(out_dir)]) == 1
    assert fake_http.requests == []
    assert not out_dir.exists()
    error = capsys.readouterr().err
    assert clonometer.TOKEN_ENV in error


def test_cli_falls_back_to_github_token_when_clonometer_token_is_unset(
    fake_http, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv(clonometer.TOKEN_ENV, raising=False)
    monkeypatch.setenv(clonometer.FALLBACK_TOKEN_ENV, "a-github-actions-token")
    fake_http.queue(traffic_payload("clones", []), http_error(404), http_error(404))
    assert clonometer.main([REPO]) == 0
    assert fake_http.requests[0].get_header("Authorization") == "Bearer a-github-actions-token"


def test_cli_honours_a_clonometer_api_override(
    fake_http, monkeypatch: pytest.MonkeyPatch, token_env
) -> None:
    monkeypatch.setenv(clonometer.API_ROOT_ENV, "http://127.0.0.1:9999")
    fake_http.queue(traffic_payload("clones", []), http_error(404), http_error(404))
    assert clonometer.main([REPO]) == 0
    assert fake_http.requests[0].full_url.startswith("http://127.0.0.1:9999/")


def test_cli_write_mode_writes_nothing_on_403(
    fake_http, token_env, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    fake_http.queue(http_error(403))
    out_dir = tmp_path / "out"
    assert clonometer.main([REPO, "--write", str(out_dir)]) == 1
    assert not out_dir.exists()
    assert "Administration read" in capsys.readouterr().err


def test_cli_write_mode_writes_nothing_on_404(
    fake_http, token_env, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    fake_http.queue(http_error(404))
    out_dir = tmp_path / "out"
    assert clonometer.main([REPO, "--write", str(out_dir)]) == 1
    assert not out_dir.exists()
    assert "Administration read" in capsys.readouterr().err


def test_cli_write_mode_writes_nothing_on_a_500_from_the_traffic_endpoint(
    fake_http, token_env, tmp_path: Path
) -> None:
    fake_http.queue(http_error(500))
    out_dir = tmp_path / "out"
    assert clonometer.main([REPO, "--write", str(out_dir)]) == 1
    assert not out_dir.exists()


def test_cli_write_mode_writes_nothing_when_the_ledger_body_is_bad_json(
    fake_http, token_env, tmp_path: Path
) -> None:
    fake_http.queue(
        traffic_payload("clones", [("2026-09-17", 1, 1)]),
        {"content": base64.b64encode(b"not json").decode("ascii")},
    )
    out_dir = tmp_path / "out"
    assert clonometer.main([REPO, "--write", str(out_dir)]) == 1
    assert not out_dir.exists()


def test_cli_write_mode_writes_nothing_when_the_ledger_schema_is_wrong(
    fake_http, token_env, tmp_path: Path
) -> None:
    bad = {"schema": 2, "repo": REPO, "since": TODAY, "days": {}}
    fake_http.queue(traffic_payload("clones", [("2026-09-17", 1, 1)]), contents_response(bad))
    out_dir = tmp_path / "out"
    assert clonometer.main([REPO, "--write", str(out_dir)]) == 1
    assert not out_dir.exists()


def test_cli_write_mode_writes_nothing_when_a_later_metric_fails(
    fake_http, token_env, tmp_path: Path
) -> None:
    """A failure on the second metric must not leave the first metric's files behind."""
    fake_http.queue(
        traffic_payload("clones", [("2026-09-17", 1, 1)]),
        http_error(404),
        http_error(404),
        http_error(403),
    )
    out_dir = tmp_path / "out"
    args = [REPO, "--metrics", "clones,views", "--write", str(out_dir)]
    assert clonometer.main(args) == 1
    assert not out_dir.exists()


def test_cli_write_mode_writes_nothing_when_the_guard_refuses_a_shrinking_total(
    fake_http,
    token_env,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Merge can only grow a total, so this forces the refusal by faking merge itself."""
    monkeypatch.setattr(clonometer, "merge", lambda _previous, _rows: ledger({}, since=TODAY))
    fake_http.queue(
        traffic_payload("clones", [("2026-09-17", 1, 1)]),
        contents_response(ledger({"2026-09-01": {"count": 500, "uniques": 1}})),
    )
    out_dir = tmp_path / "out"
    assert clonometer.main([REPO, "--write", str(out_dir)]) == 1
    assert not out_dir.exists()
    assert "smaller than the previous total" in capsys.readouterr().err


def test_cli_write_mode_writes_nothing_when_the_storage_branch_exists_but_the_ledger_does_not(
    fake_http, token_env, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The end-to-end shape of the 2026-09-20 losses: exit 1, nothing written, one clear line."""
    fake_http.queue(
        traffic_payload("clones", [("2026-09-17", 1, 1)]),
        http_error(404),
        {"name": "badges"},
    )
    out_dir = tmp_path / "out"
    assert clonometer.main([REPO, "--write", str(out_dir)]) == 1
    assert not out_dir.exists()
    err = capsys.readouterr().err
    assert "badges branch exists" in err
    assert "clones-ledger.json is missing" in err
    assert 'allow-restart to "true"' in err


def test_cli_allow_restart_recovers_a_run_when_the_branch_exists_without_a_ledger(
    fake_http, token_env, frozen_today, tmp_path: Path
) -> None:
    fake_http.queue(
        traffic_payload("clones", [("2026-09-17", 1, 1)], count=1),
        http_error(404),
    )
    out_dir = tmp_path / "out"
    assert clonometer.main([REPO, "--write", str(out_dir), "--allow-restart"]) == 0
    # No branch-existence check at all: allow-restart is trusted outright.
    assert len(fake_http.requests) == 2
    ledger_doc = json.loads((out_dir / "clones-ledger.json").read_text(encoding="utf-8"))
    assert ledger_doc["days"] == {"2026-09-17": {"count": 1, "uniques": 1}}


def test_cli_adding_views_to_a_working_clones_setup_starts_a_views_ledger(
    fake_http, token_env, frozen_today, tmp_path: Path
) -> None:
    """The README invites adding views later: that run finds the branch but no views files."""
    fake_http.queue(
        traffic_payload("clones", [("2026-09-16", 4, 2)]),
        http_error(404),
        http_error(404),
    )
    first = tmp_path / "first"
    assert clonometer.main([REPO, "--write", str(first)]) == 0
    clones_ledger = json.loads((first / "clones-ledger.json").read_text(encoding="utf-8"))
    fake_http.queue(
        traffic_payload("clones", [("2026-09-17", 1, 1)]),
        contents_response(clones_ledger),
        traffic_payload("views", [("2026-09-17", 7, 3)]),
        http_error(404),
        {"name": "badges"},
        http_error(404),
    )
    second = tmp_path / "second"
    args = [REPO, "--metrics", "clones,views", "--write", str(second)]
    assert clonometer.main(args) == 0
    assert fake_http.requests[-1].full_url == (
        f"{clonometer.DEFAULT_API_ROOT}/repos/{REPO}/contents/views.json?ref=badges"
    )
    views_ledger = json.loads((second / "views-ledger.json").read_text(encoding="utf-8"))
    assert views_ledger["days"] == {"2026-09-17": {"count": 7, "uniques": 3}}
    clones_doc = json.loads((second / "clones.json").read_text(encoding="utf-8"))
    assert clones_doc["total"] == 5


def test_cli_refuses_views_when_the_published_views_file_is_there_without_its_ledger(
    fake_http, token_env, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """views.json without views-ledger.json is the force-push sign, so it is still refused."""
    fake_http.queue(
        traffic_payload("clones", [("2026-09-17", 1, 1)]),
        contents_response(ledger({"2026-09-16": {"count": 4, "uniques": 2}})),
        traffic_payload("views", [("2026-09-17", 1, 1)]),
        http_error(404),
        {"name": "badges"},
        contents_response({"metric": "views"}),
    )
    out_dir = tmp_path / "out"
    args = [REPO, "--metrics", "clones,views", "--write", str(out_dir)]
    assert clonometer.main(args) == 1
    assert not out_dir.exists()
    assert "views-ledger.json is missing" in capsys.readouterr().err


def test_short_switches_to_millions_when_rounding_would_read_a_thousand_k() -> None:
    """999,950 rounds to 1000.0k, which is 1M, never '1000k'."""
    assert clonometer.short(999_949) == "999.9k"
    assert clonometer.short(999_950) == "1M"
    assert clonometer.short(999_999) == "1M"


def test_a_non_numeric_count_from_the_endpoint_is_one_line_not_a_traceback(
    fake_http, token_env, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    fake_http.queue(
        traffic_payload("clones", [("2026-09-17", "abc", 1)], count=5),
        http_error(404),
        http_error(404),
    )
    assert clonometer.main([REPO, "--write", str(tmp_path / "out")]) == 1
    captured = capsys.readouterr()
    assert captured.err.count("\n") == 1 and "non-numeric count" in captured.err
    assert captured.out == ""
    assert not (tmp_path / "out").exists()


def test_a_write_target_that_is_a_file_is_one_line_not_a_traceback(
    fake_http, token_env, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    fake_http.queue(
        traffic_payload("clones", [("2026-09-17", 5, 1)], count=5), http_error(404), http_error(404)
    )
    target = tmp_path / "taken"
    target.write_text("a file, not a directory", encoding="utf-8")
    assert clonometer.main([REPO, "--write", str(target)]) == 1
    captured = capsys.readouterr()
    assert captured.err.count("\n") == 1 and "could not write into" in captured.err
    assert captured.out == ""


def test_a_repository_that_is_not_owner_slash_name_is_refused_before_any_request(
    fake_http, token_env, capsys: pytest.CaptureFixture[str]
) -> None:
    for bad in ("owner", "owner/", "/name", "owner/name/", "owner/na me"):
        assert clonometer.main([bad]) == 1, bad
        assert "owner/name" in capsys.readouterr().err
    assert fake_http.requests == []


def test_a_trailing_slash_on_the_api_root_does_not_double_the_slash(
    fake_http, token_env, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(clonometer.API_ROOT_ENV, "https://ghe.example/api/v3/")
    fake_http.queue(
        traffic_payload("clones", [("2026-09-17", 5, 1)], count=5), http_error(404), http_error(404)
    )
    assert clonometer.main([REPO]) == 0
    assert fake_http.requests[0].full_url.startswith("https://ghe.example/api/v3/repos/")


def test_a_bad_timestamp_from_the_endpoint_is_one_line_not_a_traceback(
    fake_http, token_env, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    payload = traffic_payload("clones", [("2026-09-17", 5, 1)], count=5)
    payload["clones"][0]["timestamp"] = "not-a-real-timestamp"
    fake_http.queue(payload, http_error(404), http_error(404))
    assert clonometer.main([REPO, "--write", str(tmp_path / "out")]) == 1
    captured = capsys.readouterr()
    assert captured.err.count("\n") == 1 and "bad timestamp" in captured.err
    assert not (tmp_path / "out").exists()


def test_a_ledger_with_a_day_key_that_is_not_a_date_is_refused(
    fake_http, token_env, capsys: pytest.CaptureFixture[str]
) -> None:
    """A corrupt ledger is refused outright rather than parsed as far as it goes."""
    fake_http.queue(
        traffic_payload("clones", [("2026-09-17", 5, 1)], count=5),
        contents_response(ledger({"not-a-date": {"count": 1, "uniques": 1}})),
    )
    assert clonometer.main([REPO]) == 1
    captured = capsys.readouterr()
    assert captured.err.count("\n") == 1 and "not a ledger" in captured.err


# --------------------------------------------------------------------------
# Hardening: where the token may go, what the messages say, what since means
# --------------------------------------------------------------------------


def test_the_api_root_must_be_https_unless_it_is_the_local_machine() -> None:
    assert clonometer.check_api_root("https://ghe.example/api/v3/") == "https://ghe.example/api/v3"
    assert clonometer.check_api_root("http://127.0.0.1:8080") == "http://127.0.0.1:8080"
    assert clonometer.check_api_root("http://localhost:8080/") == "http://localhost:8080"
    assert clonometer.check_api_root("") == clonometer.DEFAULT_API_ROOT
    for bad in (
        "http://api.example.com",
        "http://localhost.evil.example",
        "http://127.0.0.1.evil.example",
        "http://evil.example/localhost",
        "ftp://localhost",
        "https://",
    ):
        with pytest.raises(clonometer.ClonometerError, match="must start with https://"):
            clonometer.check_api_root(bad)


def test_open_refuses_a_non_http_request_as_a_second_line_of_defense() -> None:
    """_open re-checks the scheme itself, even though check_api_root already filtered it out."""
    request = urllib.request.Request(  # noqa: S310 -- this test targets _open's own scheme check
        "ftp://localhost/ignored"
    )
    with pytest.raises(clonometer.ClonometerError, match="refusing to open"):
        clonometer._open(request)


def test_a_clear_text_api_root_is_refused_before_any_request(
    fake_http, token_env, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv(clonometer.API_ROOT_ENV, "http://evil.example")
    assert clonometer.main([REPO]) == 1
    assert "https://" in capsys.readouterr().err
    assert fake_http.requests == []


def test_a_redirect_is_refused_and_the_token_never_reaches_the_other_host(
    token_env, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """A real local server answers 302 to a second server; the second must see nothing."""
    seen_by_target: list[str] = []

    class Target(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            seen_by_target.append(self.headers.get("Authorization", ""))
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"{}")

        def log_message(self, *args):
            pass

    target = http.server.HTTPServer(("127.0.0.1", 0), Target)
    target_port = target.server_address[1]

    class Redirector(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(302)
            self.send_header("Location", f"http://127.0.0.1:{target_port}/elsewhere")
            self.end_headers()

        def log_message(self, *args):
            pass

    redirector = http.server.HTTPServer(("127.0.0.1", 0), Redirector)
    threads = [
        threading.Thread(target=s.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True)
        for s in (target, redirector)
    ]
    for thread in threads:
        thread.start()
    try:
        monkeypatch.setenv(
            clonometer.API_ROOT_ENV, f"http://127.0.0.1:{redirector.server_address[1]}"
        )
        assert clonometer.main([REPO]) == 1
        err = capsys.readouterr().err
        assert err.count("\n") == 1 and "redirect" in err
        assert seen_by_target == []
    finally:
        for server in (target, redirector):
            server.shutdown()
            server.server_close()


def test_a_403_with_the_fallback_token_says_the_fallback_can_never_work(
    fake_http, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.delenv(clonometer.TOKEN_ENV, raising=False)
    monkeypatch.setenv(clonometer.FALLBACK_TOKEN_ENV, "a-workflow-token")
    fake_http.queue(http_error(403))
    assert clonometer.main([REPO]) == 1
    err = capsys.readouterr().err
    assert "GITHUB_TOKEN can never read traffic" in err and "token input" in err


def test_a_403_on_the_ledger_names_contents_read(
    fake_http, token_env, capsys: pytest.CaptureFixture[str]
) -> None:
    fake_http.queue(traffic_payload("clones", [("2026-09-17", 5, 1)], count=5), http_error(403))
    assert clonometer.main([REPO]) == 1
    assert "Contents read" in capsys.readouterr().err


def test_the_ledger_follows_a_renamed_repository_and_since_is_a_floor(
    fake_http, token_env, frozen_today, tmp_path: Path
) -> None:
    fake_http.queue(
        traffic_payload("clones", [("2026-09-10", 3, 1), ("2026-09-17", 4, 1)], count=7),
        contents_response(ledger({"2026-09-16": {"count": 1, "uniques": 1}}, repo="owner/old")),
    )
    out_dir = tmp_path / "out"
    assert clonometer.main([REPO, "--write", str(out_dir)]) == 0
    written = json.loads((out_dir / "clones-ledger.json").read_text("utf-8"))
    assert written["repo"] == REPO
    assert written["since"] == "2026-09-10"
    assert json.loads((out_dir / "clones.json").read_text("utf-8"))["since"] == "2026-09-10"


def test_a_symlinked_output_directory_is_refused(
    fake_http, token_env, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    real = tmp_path / "real"
    real.mkdir()
    link = tmp_path / "link"
    link.symlink_to(real, target_is_directory=True)
    fake_http.queue(
        traffic_payload("clones", [("2026-09-17", 5, 1)], count=5), http_error(404), http_error(404)
    )
    assert clonometer.main([REPO, "--write", str(link)]) == 1
    assert "symbolic link" in capsys.readouterr().err
    assert list(real.iterdir()) == []


def test_short_has_a_billions_tier() -> None:
    assert clonometer.short(999_950_000) == "1B"
    assert clonometer.short(1_234_567_890) == "1.2B"
    assert clonometer.short(9_999_500) == "10M"


def patch_request_response(*, status: int = 200) -> object:
    """A queued item for a successful gist PATCH: the gist object GitHub echoes back."""
    if status == 200:
        return {"id": "x"}
    return http_error(status)


# --------------------------------------------------------------------------
# CLI: the gist flag
# --------------------------------------------------------------------------


def test_gist_id_validation_accepts_the_boundary_lengths_and_rejects_bad_ones() -> None:
    assert clonometer._valid_gist_id("a" * 20) is True
    assert clonometer._valid_gist_id("A" * 40) is True
    assert clonometer._valid_gist_id("0123456789abcdefABCD") is True
    assert clonometer._valid_gist_id("a" * 19) is False
    assert clonometer._valid_gist_id("a" * 41) is False
    assert clonometer._valid_gist_id("g" * 20) is False
    assert clonometer._valid_gist_id("") is False


def test_a_bad_gist_id_is_refused_before_any_request(
    fake_http, token_env, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out_dir = tmp_path / "out"
    args = [REPO, "--gist", "not-hex", "--write", str(out_dir)]
    assert clonometer.main(args) == 1
    assert fake_http.requests == []
    assert not out_dir.exists()
    assert "--gist" in capsys.readouterr().err


def test_read_only_mode_ignores_gist_and_sends_no_patch(
    fake_http, token_env, capsys: pytest.CaptureFixture[str]
) -> None:
    fake_http.queue(
        traffic_payload("clones", [("2026-09-17", 5, 1)], count=5), http_error(404), http_error(404)
    )
    gist_id = "a" * 20
    assert clonometer.main([REPO, "--gist", gist_id]) == 0
    methods = [request.get_method() for request in fake_http.requests]
    assert "PATCH" not in methods
    assert "gist" not in capsys.readouterr().out


def test_write_mode_without_gist_sends_no_patch(fake_http, token_env, tmp_path: Path) -> None:
    fake_http.queue(
        traffic_payload("clones", [("2026-09-17", 5, 1)], count=5), http_error(404), http_error(404)
    )
    out_dir = tmp_path / "out"
    assert clonometer.main([REPO, "--write", str(out_dir)]) == 0
    methods = [request.get_method() for request in fake_http.requests]
    assert "PATCH" not in methods


def test_gist_patch_carries_exactly_the_numbers_files_byte_identical_to_disk(
    fake_http, token_env, frozen_today, tmp_path: Path
) -> None:
    fake_http.queue(
        traffic_payload("clones", [("2026-09-17", 12, 9)], count=12, uniques=9),
        http_error(404),
        http_error(404),
        traffic_payload("views", [("2026-09-17", 7, 5)], count=7, uniques=5),
        http_error(404),
        http_error(404),
        patch_request_response(),
    )
    out_dir = tmp_path / "out"
    gist_id = "a" * 24
    args = [REPO, "--metrics", "clones,views", "--write", str(out_dir), "--gist", gist_id]
    assert clonometer.main(args) == 0

    patch_request = fake_http.requests[-1]
    assert patch_request.get_method() == "PATCH"
    assert patch_request.full_url == f"{clonometer.DEFAULT_API_ROOT}/gists/{gist_id}"
    body = json.loads(patch_request.data.decode("utf-8"))
    assert set(body["files"]) == {"clones.json", "views.json"}
    for name in ("clones.json", "views.json"):
        on_disk = (out_dir / name).read_text(encoding="utf-8")
        assert body["files"][name]["content"] == on_disk


def test_gist_patch_never_carries_a_ledger_file(
    fake_http, token_env, frozen_today, tmp_path: Path
) -> None:
    fake_http.queue(
        traffic_payload("clones", [("2026-09-17", 5, 1)], count=5),
        http_error(404),
        http_error(404),
        patch_request_response(),
    )
    out_dir = tmp_path / "out"
    gist_id = "b" * 20
    assert clonometer.main([REPO, "--write", str(out_dir), "--gist", gist_id]) == 0
    body = json.loads(fake_http.requests[-1].data.decode("utf-8"))
    assert "clones-ledger.json" not in body["files"]
    assert set(body["files"]) == {"clones.json"}


def test_gist_token_env_is_used_when_set(
    fake_http, token_env, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv(clonometer.GIST_TOKEN_ENV, "a-gist-scoped-token")
    fake_http.queue(
        traffic_payload("clones", [("2026-09-17", 5, 1)], count=5),
        http_error(404),
        http_error(404),
        patch_request_response(),
    )
    gist_id = "c" * 20
    assert clonometer.main([REPO, "--write", str(tmp_path / "out"), "--gist", gist_id]) == 0
    patch_request = fake_http.requests[-1]
    assert patch_request.get_header("Authorization") == "Bearer a-gist-scoped-token"


def test_gist_falls_back_to_the_main_token_when_the_gist_token_env_is_unset(
    fake_http, token_env, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.delenv(clonometer.GIST_TOKEN_ENV, raising=False)
    fake_http.queue(
        traffic_payload("clones", [("2026-09-17", 5, 1)], count=5),
        http_error(404),
        http_error(404),
        patch_request_response(),
    )
    gist_id = "d" * 20
    assert clonometer.main([REPO, "--write", str(tmp_path / "out"), "--gist", gist_id]) == 0
    patch_request = fake_http.requests[-1]
    assert patch_request.get_header("Authorization") == "Bearer a-fine-grained-token"


@pytest.mark.parametrize("status", [401, 403, 404])
def test_a_gist_permission_failure_names_the_gist_scope_and_the_classic_token(
    fake_http, token_env, tmp_path: Path, capsys: pytest.CaptureFixture[str], status: int
) -> None:
    fake_http.queue(
        traffic_payload("clones", [("2026-09-17", 5, 1)], count=5),
        http_error(404),
        http_error(404),
        http_error(status),
    )
    gist_id = "e" * 20
    out_dir = tmp_path / "out"
    assert clonometer.main([REPO, "--write", str(out_dir), "--gist", gist_id]) == 3
    err = capsys.readouterr().err
    assert "gist scope" in err and "classic token" in err
    assert f"HTTP {status}" in err


def test_a_gist_failure_leaves_the_branch_files_on_disk_and_prints_what_was_written(
    fake_http, token_env, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    fake_http.queue(
        traffic_payload("clones", [("2026-09-17", 5, 1)], count=5),
        http_error(404),
        http_error(404),
        http_error(500),
    )
    gist_id = "f" * 20
    out_dir = tmp_path / "out"
    assert clonometer.main([REPO, "--write", str(out_dir), "--gist", gist_id]) == 3
    assert sorted(p.name for p in out_dir.iterdir()) == ["clones-ledger.json", "clones.json"]
    out = capsys.readouterr()
    assert "clones: wrote" in out.out
    assert "500" in out.err


def test_a_gist_other_http_failure_is_one_line_naming_the_status(
    fake_http, token_env, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    fake_http.queue(
        traffic_payload("clones", [("2026-09-17", 5, 1)], count=5),
        http_error(404),
        http_error(404),
        http_error(500),
    )
    gist_id = "1" * 20
    assert clonometer.main([REPO, "--write", str(tmp_path / "out"), "--gist", gist_id]) == 3
    err = capsys.readouterr().err
    assert err.count("\n") == 1
    assert "gist scope" not in err


def test_gist_success_prints_a_line_naming_the_gist_url(
    fake_http, token_env, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    fake_http.queue(
        traffic_payload("clones", [("2026-09-17", 5, 1)], count=5),
        http_error(404),
        http_error(404),
        patch_request_response(),
    )
    gist_id = "2" * 20
    assert clonometer.main([REPO, "--write", str(tmp_path / "out"), "--gist", gist_id]) == 0
    out = capsys.readouterr().out
    assert f"https://gist.github.com/{gist_id}" in out
    assert "clones.json" in out


def test_the_guard_and_schema_messages_say_what_to_do(
    fake_http, token_env, capsys: pytest.CaptureFixture[str]
) -> None:
    fake_http.queue(
        traffic_payload("clones", [("2026-09-17", 1, 1)], count=1),
        contents_response(ledger({"2026-09-17": {"count": 10, "uniques": 1}})),
    )
    assert clonometer.main([REPO]) == 0  # max keeps 10, total never shrinks
    fake_http.queue(
        traffic_payload("clones", [], count=0),
        contents_response({"schema": 2, "days": {}}),
    )
    assert clonometer.main([REPO]) == 1
    assert "delete it there to start the count again" in capsys.readouterr().err


# --------------------------------------------------------------------------
# The schedule gate: runs per day, slots, catch-up
# --------------------------------------------------------------------------


def at(hour: int, minute: int = 17, day: int = 17) -> datetime:
    return datetime(2026, 9, day, hour, minute, tzinfo=UTC)


def ran_at(moment: datetime) -> dict:
    """A clones ledger contents response whose last run counted at ``moment``."""
    doc = ledger({"2026-09-16": {"count": 3, "uniques": 2}})
    doc["last_run"] = moment.strftime("%Y-%m-%dT%H:%M:%SZ")
    return contents_response(doc)


@pytest.mark.parametrize(
    ("value", "runs"),
    [("", 2), ("   ", 2), ("1", 1), ("3", 3), (" 4 ", 4), ("24", 24)],
)
def test_runs_per_day_reads_a_usable_value_without_a_note(value: str, runs: int) -> None:
    assert clonometer.runs_per_day(value) == (runs, "")


@pytest.mark.parametrize(
    ("value", "runs", "says"),
    [
        ("abc", 2, "not a whole number"),
        ("2.5", 2, "not a whole number"),
        ("0", 1, "outside 1 to 24"),
        ("-3", 1, "outside 1 to 24"),
        ("25", 24, "outside 1 to 24"),
        ("1000", 24, "outside 1 to 24"),
    ],
)
def test_runs_per_day_guards_and_clamps_a_bad_value_and_says_so(
    value: str, runs: int, says: str
) -> None:
    got, note = clonometer.runs_per_day(value)
    assert got == runs
    assert says in note
    assert f"using {runs}" in note


@pytest.mark.parametrize(
    ("runs", "hours"),
    [
        (1, [3]),
        (2, [3, 15]),
        (3, [3, 11, 19]),
        (4, [3, 9, 15, 21]),
        (5, [3, 7, 12, 17, 22]),
        (24, list(range(24))),
    ],
)
def test_slots_spread_evenly_across_the_utc_day_from_three(runs: int, hours: list[int]) -> None:
    assert clonometer.slot_hours(runs) == hours


def test_the_latest_slot_reaches_back_to_yesterday_before_the_first_slot() -> None:
    assert clonometer.latest_slot(at(2), 2) == at(15, 0, day=16)
    assert clonometer.latest_slot(at(3, 0), 2) == at(3, 0)
    assert clonometer.latest_slot(at(14, 59), 2) == at(3, 0)
    assert clonometer.latest_slot(at(23), 2) == at(15, 0)
    assert clonometer.latest_slot(at(8), 24) == at(8, 0)


@pytest.mark.parametrize("value", [None, "", "yesterday", 17, "2026-09-17T03:17:42"])
def test_last_run_is_none_when_the_ledger_does_not_say_when_in_utc(value: object) -> None:
    doc = ledger({})
    if value is not None:
        doc["last_run"] = value
    assert clonometer.last_run(doc) is None


def test_last_run_reads_the_utc_moment_the_ledger_records() -> None:
    doc = ledger({})
    doc["last_run"] = "2026-09-17T03:17:42Z"
    assert clonometer.last_run(doc) == NOW


def _due(now: datetime, runs: int = 2) -> str:
    return clonometer.due("https://api.github.com", REPO, "badges", "t", runs, now)


def test_a_tick_in_a_slot_hour_with_the_slot_undone_is_due(fake_http) -> None:
    fake_http.queue(ran_at(at(15, 20, day=16)))
    assert _due(at(3)) == "due: this tick is the 03:00 UTC slot"
    # The one request is the clones ledger, never traffic.
    assert len(fake_http.requests) == 1
    assert "/contents/clones-ledger.json?ref=badges" in fake_http.requests[0].full_url


def test_a_tick_after_the_slot_already_ran_is_skipped(fake_http) -> None:
    fake_http.queue(ran_at(at(3, 18)))
    assert _due(at(4)) == "skip: the 03:00 UTC slot already ran at 2026-09-17 03:18 UTC"
    fake_http.queue(ran_at(at(3, 18)))
    assert _due(at(14)).startswith("skip:")


def test_a_tick_off_the_slot_hour_catches_up_a_slot_github_delayed_or_skipped(fake_http) -> None:
    fake_http.queue(ran_at(at(15, 20, day=16)))
    line = _due(at(5))
    assert line == (
        "due: catching up on the 03:00 UTC slot; the last run was at 2026-09-16 15:20 UTC"
    )


def test_a_ledger_older_than_a_whole_slot_period_catches_up_on_any_tick(fake_http) -> None:
    fake_http.queue(ran_at(at(3, 17, day=10)))
    assert _due(at(9)).startswith("due: catching up on the 03:00 UTC slot")


def test_more_runs_a_day_make_more_ticks_due(fake_http) -> None:
    fake_http.queue(ran_at(at(3, 18)))
    assert _due(at(9), runs=2).startswith("skip:")
    fake_http.queue(ran_at(at(3, 18)))
    assert _due(at(9), runs=4) == "due: this tick is the 09:00 UTC slot"


def test_a_first_run_with_no_ledger_is_due(fake_http) -> None:
    fake_http.queue(http_error(404))
    assert _due(at(10)) == "due: the ledger records no run yet, so the 03:00 UTC slot counts now"
    # No second look at the branch: the gate only decides, the count step refuses.
    assert len(fake_http.requests) == 1


def test_a_ledger_that_cannot_be_read_lets_the_tick_count(fake_http) -> None:
    fake_http.queue(http_error(500))
    assert _due(at(10)).startswith("due: the ledger could not be read (")


def test_cli_due_prints_one_line_writes_nothing_and_exits_zero(
    fake_http, token_env, monkeypatch: pytest.MonkeyPatch, capsys, tmp_path: Path
) -> None:
    monkeypatch.setattr(clonometer, "now_utc", lambda: at(4))
    monkeypatch.chdir(tmp_path)
    fake_http.queue(ran_at(at(3, 18)))
    assert clonometer.main([REPO, "--due", "2"]) == 0
    captured = capsys.readouterr()
    assert captured.out.startswith("skip: the 03:00 UTC slot")
    assert captured.out.count("\n") == 1
    assert captured.err == ""
    assert list(tmp_path.iterdir()) == []


def test_cli_due_with_a_bad_value_says_so_on_stderr_and_uses_the_fallback(
    fake_http, token_env, monkeypatch: pytest.MonkeyPatch, capsys
) -> None:
    monkeypatch.setattr(clonometer, "now_utc", lambda: at(9))
    fake_http.queue(ran_at(at(3, 18)))
    assert clonometer.main([REPO, "--due", "lots", "--branch", "store"]) == 0
    captured = capsys.readouterr()
    assert captured.out.startswith("skip:")
    assert "not a whole number; using 2" in captured.err
    assert "ref=store" in fake_http.requests[0].full_url


def test_cli_due_without_a_token_lets_the_tick_count(
    monkeypatch: pytest.MonkeyPatch, capsys
) -> None:
    monkeypatch.delenv(clonometer.TOKEN_ENV, raising=False)
    monkeypatch.delenv(clonometer.FALLBACK_TOKEN_ENV, raising=False)
    assert clonometer.main([REPO, "--due", ""]) == 0
    out = capsys.readouterr().out
    assert out.startswith("due: ")
    assert "count step reports it" in out


# --------------------------------------------------------------------------
# A newest traffic row older than yesterday is said, not hidden
# --------------------------------------------------------------------------


def test_stale_note_is_empty_when_yesterday_is_the_newest_row() -> None:
    rows = [{"timestamp": "2026-09-15T00:00:00Z"}, {"timestamp": "2026-09-16T00:00:00Z"}]
    assert clonometer.stale_note("clones", rows, TODAY) == ""
    assert clonometer.stale_note("clones", [{"timestamp": "2026-09-17T00:00:00Z"}], TODAY) == ""


def test_stale_note_names_the_newest_row_when_github_has_not_published_yesterday() -> None:
    note = clonometer.stale_note("views", [{"timestamp": "2026-09-15T00:00:00Z"}], TODAY)
    assert note.startswith("views: the newest traffic row is 2026-09-15, older than 2026-09-16")
    assert "the next run slot asks again" in note
    assert "is none, older than" in clonometer.stale_note("clones", [], TODAY)


def test_a_run_whose_newest_row_is_stale_says_so_and_still_writes(
    fake_http, token_env, frozen_today, tmp_path: Path, capsys
) -> None:
    fake_http.queue(
        traffic_payload("clones", [("2026-09-14", 4, 2)], count=4),
        http_error(404),
        http_error(404),
    )
    out_dir = tmp_path / "out"
    assert clonometer.main([REPO, "--write", str(out_dir)]) == 0
    out = capsys.readouterr().out
    assert "clones: the newest traffic row is 2026-09-14, older than 2026-09-16" in out
    written = json.loads((out_dir / "clones-ledger.json").read_text("utf-8"))
    assert written["last_run"] == "2026-09-17T03:17:42Z"


def test_write_uses_the_one_pair_of_file_names(tmp_path: Path) -> None:
    assert clonometer.numbers_name("views") == "views.json"
    assert clonometer.ledger_name("views") == "views-ledger.json"
    numbers, ledger = clonometer.write(tmp_path, "views", {"a": 1}, {"b": 2})
    assert (numbers.name, ledger.name) == (
        clonometer.numbers_name("views"),
        clonometer.ledger_name("views"),
    )


def test_last7_ends_on_the_newest_day_the_ledger_holds(monkeypatch: pytest.MonkeyPatch) -> None:
    """GitHub has no row for the run's own day, so the 7 days end yesterday."""
    counts = {f"2026-09-{d:02d}": d for d in range(1, 17)}
    monkeypatch.setattr(
        clonometer,
        "read_ledger",
        lambda *_a, **_k: ledger({day: {"count": c, "uniques": 1} for day, c in counts.items()}),
    )
    monkeypatch.setattr(
        clonometer,
        "fetch_traffic",
        lambda *_a, **_k: traffic_payload("clones", [("2026-09-16", 16, 1)]),
    )
    args = clonometer.argparse.Namespace(
        repo=REPO,
        metrics="clones",
        branch="b",
        gist=None,
        allow_restart=False,
    )
    results, _ = clonometer._compute(args, "tok", "https://api.github.com", TODAY)
    document, _ledger = results[0]
    assert document["last7"] == sum(range(10, 17))
    assert document["updated"] == TODAY
