from __future__ import annotations

import logging
import os
from collections import defaultdict
from dataclasses import dataclass
from typing import Any

from ckanapi import RemoteCKAN
from dateutil.parser import parse as parse_date

DEFAULT_PAGE_SIZE = 1000
DEFAULT_STATE_QUERY = "state:active"
DEFAULT_DRY_RUN = True

ENV_CKAN_BASE_URL = "CKAN_BASE_URL"
ENV_CKAN_API_KEY = "CKAN_API_KEY"
ENV_CKAN_PAGE_SIZE = "CKAN_PAGE_SIZE"
ENV_CKAN_STATE_QUERY = "CKAN_STATE_QUERY"
ENV_CKAN_DRY_RUN = "CKAN_DRY_RUN"


@dataclass(frozen=True)
class DeduplicationSettings:
    base_url: str
    api_key: str | None
    page_size: int = DEFAULT_PAGE_SIZE
    state_query: str = DEFAULT_STATE_QUERY
    dry_run: bool = DEFAULT_DRY_RUN


@dataclass(frozen=True)
class DuplicateGroupResult:
    uri: str
    kept_package: dict[str, Any]
    deleted_packages: tuple[dict[str, Any], ...]


@dataclass(frozen=True)
class DeduplicationSummary:
    total_packages: int
    packages_with_uri: int
    duplicate_groups: int
    kept_packages: int
    deleted_packages: int
    dry_run: bool
    results: tuple[DuplicateGroupResult, ...]


def _get_bool_env(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _get_int_env(name: str, default: int) -> int:
    raw = os.getenv(name)
    if raw is None or raw.strip() == "":
        return default
    return int(raw)


def load_settings_from_env() -> DeduplicationSettings:
    base_url = os.getenv(ENV_CKAN_BASE_URL)
    api_key = os.getenv(ENV_CKAN_API_KEY)

    if not base_url:
        raise ValueError(f"{ENV_CKAN_BASE_URL} is required")
    if not api_key and not _get_bool_env(ENV_CKAN_DRY_RUN, DEFAULT_DRY_RUN):
        raise ValueError(f"{ENV_CKAN_API_KEY} is required")

    return DeduplicationSettings(
        base_url=base_url,
        api_key=api_key or None,
        page_size=_get_int_env(ENV_CKAN_PAGE_SIZE, DEFAULT_PAGE_SIZE),
        state_query=os.getenv(ENV_CKAN_STATE_QUERY, DEFAULT_STATE_QUERY),
        dry_run=_get_bool_env(ENV_CKAN_DRY_RUN, DEFAULT_DRY_RUN),
    )


def build_client(base_url: str, api_key: str | None = None) -> RemoteCKAN:
    if api_key:
        return RemoteCKAN(base_url, apikey=api_key)
    return RemoteCKAN(base_url)


def extract_uri(package: dict[str, Any]) -> str | None:
    uri = package.get("uri")
    if uri:
        return str(uri).strip()

    for extra in package.get("extras", []):
        if extra.get("key") == "uri" and extra.get("value"):
            return str(extra["value"]).strip()

    return None


def group_packages_by_uri(packages: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for package in packages:
        uri = extract_uri(package)
        if uri:
            grouped[uri].append(package)
    return dict(grouped)


def parse_metadata_modified(package: dict[str, Any]):
    return parse_date(package["metadata_modified"])


def fetch_packages(client: RemoteCKAN, page_size: int, state_query: str) -> list[dict[str, Any]]:
    start = 0
    packages: list[dict[str, Any]] = []

    while True:
        result = client.action.package_search(q=state_query, start=start, rows=page_size)
        packages.extend(result.get("results", []))
        total = result.get("count", len(packages))
        if start + page_size >= total:
            break
        start += page_size

    return packages


def select_latest_package(packages: list[dict[str, Any]]) -> dict[str, Any]:
    if not packages:
        raise ValueError("packages must not be empty")
    return sorted(packages, key=parse_metadata_modified, reverse=True)[0]


def run_deduplication(
    client: RemoteCKAN,
    *,
    dry_run: bool = DEFAULT_DRY_RUN,
    page_size: int = DEFAULT_PAGE_SIZE,
    state_query: str = DEFAULT_STATE_QUERY,
    logger: logging.Logger | None = None,
) -> DeduplicationSummary:
    logger = logger or logging.getLogger(__name__)

    packages = fetch_packages(client, page_size=page_size, state_query=state_query)
    logger.info("Fetched %s active packages", len(packages))

    grouped_packages = group_packages_by_uri(packages)
    duplicate_groups = {uri: pkg_group for uri, pkg_group in grouped_packages.items() if len(pkg_group) > 1}

    results: list[DuplicateGroupResult] = []
    kept_packages = 0
    deleted_packages = 0

    for uri, pkg_group in sorted(duplicate_groups.items()):
        ordered_group = sorted(pkg_group, key=parse_metadata_modified, reverse=True)
        kept_package = ordered_group[0]
        packages_to_delete = ordered_group[1:]

        results.append(
            DuplicateGroupResult(
                uri=uri,
                kept_package=kept_package,
                deleted_packages=tuple(packages_to_delete),
            )
        )

        kept_packages += 1
        deleted_packages += len(packages_to_delete)

        logger.info("Keeping %s for URI %s", kept_package.get("name"), uri)
        for package in packages_to_delete:
            if dry_run:
                logger.info(
                    "Dry-run: would delete %s (modified %s)",
                    package.get("name"),
                    package.get("metadata_modified"),
                )
                continue

            logger.info(
                "Deleting %s (modified %s)",
                package.get("name"),
                package.get("metadata_modified"),
            )
            client.action.package_patch(id=package["id"], state="deleted")

    summary = DeduplicationSummary(
        total_packages=len(packages),
        packages_with_uri=sum(len(pkg_group) for pkg_group in grouped_packages.values()),
        duplicate_groups=len(duplicate_groups),
        kept_packages=kept_packages,
        deleted_packages=deleted_packages,
        dry_run=dry_run,
        results=tuple(results),
    )

    logger.info(
        "Deduplication completed: total=%s with_uri=%s duplicate_groups=%s kept=%s deleted=%s dry_run=%s",
        summary.total_packages,
        summary.packages_with_uri,
        summary.duplicate_groups,
        summary.kept_packages,
        summary.deleted_packages,
        summary.dry_run,
    )
    return summary


def run_from_env(logger: logging.Logger | None = None) -> DeduplicationSummary:
    settings = load_settings_from_env()
    client = build_client(settings.base_url, settings.api_key)
    return run_deduplication(
        client,
        dry_run=settings.dry_run,
        page_size=settings.page_size,
        state_query=settings.state_query,
        logger=logger,
    )


def main() -> None:
    logging.basicConfig(level=logging.INFO)
    run_from_env()


if __name__ == "__main__":
    main()
