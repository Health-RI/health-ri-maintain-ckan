from __future__ import annotations

from ckan_dedup import (
    DEFAULT_DRY_RUN,
    extract_uri,
    group_packages_by_uri,
    run_deduplication,
    select_latest_package,
)


class FakeAction:
    def __init__(self, search_results):
        self.search_results = search_results
        self.deleted = []

    def package_search(self, **kwargs):
        return self.search_results

    def package_patch(self, **kwargs):
        self.deleted.append(kwargs)
        return kwargs


class FakeClient:
    def __init__(self, search_results):
        self.action = FakeAction(search_results)


def test_extract_uri_supports_top_level_and_extras():
    assert extract_uri({"uri": "https://example.com/top"}) == "https://example.com/top"
    assert extract_uri({"extras": [{"key": "uri", "value": "https://example.com/extra"}]}) == "https://example.com/extra"
    assert extract_uri({"extras": [{"key": "other", "value": "x"}]}) is None


def test_group_packages_by_uri_ignores_packages_without_uri():
    grouped = group_packages_by_uri(
        [
            {"name": "a", "uri": "https://example.com/a"},
            {"name": "b", "extras": [{"key": "uri", "value": "https://example.com/a"}]},
            {"name": "c"},
        ]
    )

    assert list(grouped.keys()) == ["https://example.com/a"]
    assert [pkg["name"] for pkg in grouped["https://example.com/a"]] == ["a", "b"]


def test_select_latest_package_chooses_most_recent():
    packages = [
        {"name": "old", "metadata_modified": "2024-01-01T00:00:00Z"},
        {"name": "new", "metadata_modified": "2025-01-01T00:00:00Z"},
    ]

    assert select_latest_package(packages)["name"] == "new"


def test_run_deduplication_dry_run_does_not_delete():
    search_results = {
        "count": 2,
        "results": [
            {
                "id": "1",
                "name": "older",
                "metadata_modified": "2024-01-01T00:00:00Z",
                "uri": "https://example.com/a",
            },
            {
                "id": "2",
                "name": "newer",
                "metadata_modified": "2025-01-01T00:00:00Z",
                "extras": [{"key": "uri", "value": "https://example.com/a"}],
            },
        ],
    }

    client = FakeClient(search_results)
    summary = run_deduplication(client, dry_run=DEFAULT_DRY_RUN, page_size=1000, state_query="state:active")

    assert summary.total_packages == 2
    assert summary.duplicate_groups == 1
    assert summary.deleted_packages == 1
    assert client.action.deleted == []


def test_run_deduplication_deletes_when_not_dry_run():
    search_results = {
        "count": 2,
        "results": [
            {
                "id": "1",
                "name": "older",
                "metadata_modified": "2024-01-01T00:00:00Z",
                "uri": "https://example.com/a",
            },
            {
                "id": "2",
                "name": "newer",
                "metadata_modified": "2025-01-01T00:00:00Z",
                "extras": [{"key": "uri", "value": "https://example.com/a"}],
            },
        ],
    }

    client = FakeClient(search_results)
    summary = run_deduplication(client, dry_run=False, page_size=1000, state_query="state:active")

    assert summary.deleted_packages == 1
    assert client.action.deleted == [{"id": "1", "state": "deleted"}]
