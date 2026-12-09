#!/usr/bin/env python3
"""Build the online plugin list: the packages of this repository and the Spakky plugins on PyPI.

PyPI has no search API, so this follows what pytest's plugin list does: read
the names of all projects from the simple index, keep those that start with
`spakky-`, and ask the JSON API about each one. A name alone does not make a
plugin, so the latest wheel of each candidate is downloaded and only a wheel
with a `spakky.plugins` entry point is listed. The wheel is read as a zip
archive in memory: nothing is installed, imported, executed or extracted.

A package of this repository is `official` and its entry comes from the
repository, not from PyPI. Every other plugin is `community`: its entry comes
from the `spakky-plugin.toml` in its wheel, or from its summary when it ships
none.

Usage:
    uv run python scripts/collect_pypi_plugins.py --output plugins.json
    uv run python scripts/collect_pypi_plugins.py --previous old.json --output plugins.json
    uv run python scripts/collect_pypi_plugins.py --official-only --output plugins.json
"""

from __future__ import annotations

import hashlib
import io
import json
import tomllib
import urllib.error
import urllib.request
import zipfile
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Annotated
from urllib.parse import urlsplit

import typer

from build_plugin_catalog import listed_members, member_entry
from lib.config import WORKSPACE_ROOT
from lib.console import print_error, print_info, print_success, print_warning
from lib.errors import ScriptError
from lib.plugin_catalog import (
    COMMUNITY,
    DISTRIBUTION_PREFIX,
    SCHEMA_VERSION,
    CatalogError,
    catalog_document,
    entry_point_modules,
    metadata_path,
    minimal_entry,
    normalized,
    package_entry,
    settings_variables,
)
from lib.workspace import get_workspace_members

app = typer.Typer(
    help="Collect the Spakky plugins on PyPI into the online plugin list."
)

type Fetch = Callable[[str, str | None, int], bytes | None]
"""Get a URL with an optional `Accept` header and a size limit; None when it does not exist."""

SIMPLE_INDEX = "https://pypi.org/simple/"
SIMPLE_INDEX_JSON = "application/vnd.pypi.simple.v1+json"
PROJECT_JSON = "https://pypi.org/pypi/{name}/json"
ALLOWED_HOSTS = frozenset({"pypi.org", "files.pythonhosted.org"})
"""Hosts this script reads from; a file URL that points elsewhere is not followed."""

USER_AGENT = "spakky-plugin-catalog (+https://github.com/E5presso/spakky-framework)"
TIMEOUT_SECONDS = 30
MAX_INDEX_BYTES = 256 * 1024 * 1024
MAX_PROJECT_BYTES = 16 * 1024 * 1024
MAX_WHEEL_BYTES = 20 * 1024 * 1024
MAX_MEMBER_BYTES = 1024 * 1024
MAX_SOURCE_FILES = 500
MAX_SOURCE_BYTES = 8 * 1024 * 1024
"""Python files of one wheel that are searched for settings classes."""

INACTIVE = "Development Status :: 7 - Inactive"
WHEEL_TYPE = "bdist_wheel"
PURE_WHEEL_SUFFIX = "-py3-none-any.whl"
ENTRY_POINTS_SUFFIX = ".dist-info/entry_points.txt"
EXTENSION_MANIFESTS = "extensions/*/pyproject.toml"
"""Tools of this repository that are published on PyPI without being workspace members."""

NOT_FOUND = 404


class FetchError(ScriptError):
    """Raised when PyPI cannot be read."""

    def __init__(self, url: str, reason: str) -> None:
        self.url = url
        self.message = f"cannot read {url}: {reason}"
        super().__init__()


def fetch_from_pypi(url: str, accept: str | None, limit: int) -> bytes | None:
    """Get `url` from PyPI over HTTPS.

    Args:
        url: An `https://` URL on one of `ALLOWED_HOSTS`.
        accept: Value of the `Accept` header, if any.
        limit: Most bytes the body may have.

    Returns:
        The body, or None for a project PyPI lists but does not serve.

    Raises:
        FetchError: For another host, a failed request or a body over the limit.
    """
    parts = urlsplit(url)
    if parts.scheme != "https" or parts.hostname not in ALLOWED_HOSTS:
        raise FetchError(url, "not an https URL of PyPI")
    headers = {"User-Agent": USER_AGENT}
    if accept is not None:
        headers["Accept"] = accept
    request = urllib.request.Request(url, headers=headers)  # noqa: S310 - scheme and host are checked above
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:  # noqa: S310 - scheme and host are checked above
            body = response.read(limit + 1)
    except urllib.error.HTTPError as error:
        if error.code == NOT_FOUND:
            return None
        raise FetchError(url, f"HTTP {error.code}") from error
    except (urllib.error.URLError, TimeoutError, OSError) as error:
        raise FetchError(url, str(error)) from error
    if len(body) > limit:
        raise FetchError(url, f"larger than {limit} bytes")
    return body


def first_party_names(root: Path, members: list[str]) -> set[str]:
    """Return the distribution names this repository publishes.

    A name is first-party because a manifest of this repository declares it:
    the workspace members and the tools under `extensions/`. Such a package is
    never listed as a community plugin, whatever PyPI says about it.

    Args:
        root: Repository root.
        members: Member paths of the root `pyproject.toml`.
    """
    manifests = [root / member / "pyproject.toml" for member in members]
    manifests.extend(sorted(root.glob(EXTENSION_MANIFESTS)))
    names: set[str] = set()
    for manifest in manifests:
        if not manifest.is_file():
            continue
        with open(manifest, "rb") as file:
            name = tomllib.load(file).get("project", {}).get("name")
        if isinstance(name, str):
            names.add(normalized(name))
    return names


def candidates(index: bytes, first_party: set[str]) -> dict[str, int]:
    """Return the PyPI projects that may be community plugins, each with its last serial.

    Args:
        index: Body of the simple index as JSON.
        first_party: Normalized names this repository publishes.

    Raises:
        CatalogError: If the body is not the simple index.
    """
    try:
        projects = json.loads(index)["projects"]
    except (ValueError, KeyError, TypeError) as error:
        raise CatalogError(
            "the simple index of PyPI is not what this script reads"
        ) from error
    found: dict[str, int] = {}
    for project in projects:
        name = normalized(str(project.get("name", "")))
        if name.startswith(DISTRIBUTION_PREFIX) and name not in first_party:
            serial = project.get("_last-serial")
            found[name] = serial if isinstance(serial, int) else -1
    return dict(sorted(found.items()))


def latest_wheel(project: Mapping[str, object]) -> Mapping[str, object] | None:
    """Return the wheel of the latest release to read, or None when there is none to read.

    A project marked inactive, a release without a wheel, and a wheel that is
    yanked, too large or not on PyPI's file host are all left out.

    Args:
        project: Parsed body of PyPI's JSON API for one project.
    """
    info = project.get("info")
    files = project.get("urls")
    if not isinstance(info, dict) or not isinstance(files, list):
        return None
    if INACTIVE in (info.get("classifiers") or []):
        return None
    wheels = [
        file
        for file in files
        if isinstance(file, dict)
        and file.get("packagetype") == WHEEL_TYPE
        and not file.get("yanked")
        and isinstance(file.get("url"), str)
        and isinstance(file.get("size"), int)
        and file["size"] <= MAX_WHEEL_BYTES
        and urlsplit(file["url"]).hostname in ALLOWED_HOSTS
    ]
    pure = [
        wheel
        for wheel in wheels
        if str(wheel.get("filename", "")).endswith(PURE_WHEEL_SUFFIX)
    ]
    return next(iter(pure or wheels), None)


def _safe(name: str) -> bool:
    """Tell whether an archive member name stays inside the archive's root."""
    return not (
        name.startswith("/") or "\\" in name or ":" in name or ".." in name.split("/")
    )


def _member(archive: zipfile.ZipFile, name: str) -> str | None:
    """Return the text of a member, or None when it is missing, too large or not UTF-8."""
    try:
        details = archive.getinfo(name)
    except KeyError:
        return None
    if details.file_size > MAX_MEMBER_BYTES:
        return None
    with archive.open(details) as file:
        data = file.read(MAX_MEMBER_BYTES + 1)
    if len(data) > MAX_MEMBER_BYTES:
        return None
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return None


def _sources(archive: zipfile.ZipFile, names: list[str], package: str) -> list[str]:
    """Return the Python sources of a package, up to a number of files and of bytes."""
    sources: list[str] = []
    total = 0
    for name in names:
        if len(sources) >= MAX_SOURCE_FILES:
            break
        if not (name.startswith(package) and name.endswith(".py")):
            continue
        text = _member(archive, name)
        if text is None:
            continue
        total += len(text)
        if total > MAX_SOURCE_BYTES:
            break
        sources.append(text)
    return sources


def wheel_entry(
    wheel: bytes, distribution: str, summary: str
) -> dict[str, object] | None:
    """Return the list entry of a wheel, or None when the wheel is not a Spakky plugin.

    Args:
        wheel: Bytes of the wheel.
        distribution: Distribution name PyPI knows the project by.
        summary: `info.summary` of the project, used when the wheel has no metadata file.

    Raises:
        CatalogError: If the distribution name is not usable.
    """
    try:
        archive = zipfile.ZipFile(io.BytesIO(wheel))
    except zipfile.BadZipFile:
        return None
    with archive:
        names = [name for name in archive.namelist() if _safe(name)]
        entry_points = next(
            (
                name
                for name in names
                if name.endswith(ENTRY_POINTS_SUFFIX) and name.count("/") == 1
            ),
            None,
        )
        if entry_points is None:
            return None
        modules = entry_point_modules(_member(archive, entry_points) or "")
        if not modules:
            return None
        for module in modules:
            path = metadata_path(module)
            metadata = _member(archive, path) if path in names else None
            if metadata is None:
                continue
            package = path.rsplit("/", 1)[0] + "/"
            sources = _sources(archive, sorted(names), package)
            try:
                return package_entry(
                    distribution,
                    COMMUNITY,
                    metadata,
                    settings_variables(sources, strict=False),
                    strict=False,
                )
            except CatalogError as error:
                print_warning(
                    f"{distribution}: metadata file ignored ({error.message})"
                )
                break
    return minimal_entry(distribution, summary, COMMUNITY)


def community_entry(fetch: Fetch, name: str, serial: int) -> dict[str, object] | None:
    """Return the entry of one PyPI project, or None when it is not a plugin.

    Args:
        fetch: How PyPI is read.
        name: Normalized project name.
        serial: Last serial of the project in the simple index.

    Raises:
        FetchError: If PyPI cannot be read.
    """
    body = fetch(PROJECT_JSON.format(name=name), None, MAX_PROJECT_BYTES)
    if body is None:
        return None
    try:
        project = json.loads(body)
    except ValueError:
        return None
    if not isinstance(project, dict):
        return None
    wheel = latest_wheel(project)
    if wheel is None:
        return None
    data = fetch(str(wheel["url"]), None, MAX_WHEEL_BYTES)
    digests = wheel.get("digests")
    expected = digests.get("sha256") if isinstance(digests, dict) else None
    if data is None or hashlib.sha256(data).hexdigest() != expected:
        return None
    info = project["info"]
    try:
        entry = wheel_entry(data, name, str(info.get("summary") or ""))
    except CatalogError as error:
        print_warning(f"{name}: left out ({error.message})")
        return None
    # Anyone can upload a wheel: a broken archive, an unknown compression or a source
    # that overflows the parser leaves that project out, not the whole list.
    except Exception as error:  # noqa: BLE001 - the wheel is untrusted input
        print_warning(
            f"{name}: left out ({type(error).__name__} while reading the wheel)"
        )
        return None
    if entry is None:
        return None
    entry["version"] = str(info.get("version") or "")
    entry["serial"] = serial
    return entry


def community_of(document: Mapping[str, object] | None) -> list[dict[str, object]]:
    """Return the community entries of a list published before.

    Args:
        document: The list, or None when there is none of this schema.
    """
    if document is None or document.get("schema") != SCHEMA_VERSION:
        return []
    packages = document.get("packages")
    return [
        entry
        for entry in (packages if isinstance(packages, list) else [])
        if isinstance(entry, dict) and entry.get("publisher") == COMMUNITY
    ]


def collect(
    fetch: Fetch,
    official: list[dict[str, object]],
    first_party: set[str],
    previous: Mapping[str, object] | None = None,
) -> dict[str, object]:
    """Return the online list: the official entries and the community plugins on PyPI.

    A community entry of `previous` whose serial PyPI has not moved past is
    kept as it is, without a request for that project.

    Args:
        fetch: How PyPI is read.
        official: Entries of this repository's packages.
        first_party: Normalized names this repository publishes.
        previous: The list published before, if there is one of this schema.

    Raises:
        FetchError: If PyPI cannot be read.
        CatalogError: If the simple index is not readable.
    """
    index = fetch(SIMPLE_INDEX, SIMPLE_INDEX_JSON, MAX_INDEX_BYTES)
    if index is None:
        raise FetchError(SIMPLE_INDEX, "not found")
    known = {str(entry.get("package")): entry for entry in community_of(previous)}
    entries = list(official)
    for name, serial in candidates(index, first_party).items():
        kept = known.get(name)
        if kept is not None and serial >= 0 and kept.get("serial") == serial:
            entries.append(kept)
            continue
        entry = community_entry(fetch, name, serial)
        if entry is not None:
            entries.append(entry)
    return catalog_document(entries)


@app.command()
def main(
    output: Annotated[
        Path, typer.Option("--output", "-o", help="File to write the list to.")
    ],
    previous: Annotated[
        Path | None,
        typer.Option(
            "--previous",
            help="The list published before; unchanged projects are kept from it.",
        ),
    ] = None,
    official_only: Annotated[
        bool,
        typer.Option(
            "--official-only",
            help="Do not read PyPI: list only the packages of this repository.",
        ),
    ] = False,
) -> None:
    """Write the online plugin list."""
    try:
        members = get_workspace_members()
        official = [
            member_entry(WORKSPACE_ROOT, member) for member in listed_members(members)
        ]
        if official_only:
            document = catalog_document(official)
        else:
            before: Mapping[str, object] | None = None
            if previous is not None and previous.is_file():
                try:
                    loaded = json.loads(previous.read_text(encoding="utf-8"))
                except ValueError:
                    loaded = None
                before = loaded if isinstance(loaded, dict) else None
            try:
                document = collect(
                    fetch_from_pypi,
                    official,
                    first_party_names(WORKSPACE_ROOT, members),
                    before,
                )
            except FetchError as error:
                # PyPI being away must not take the official packages off the list.
                print_warning(
                    f"{error.message}; the community plugins of the last list are kept"
                )
                document = catalog_document([*official, *community_of(before)])
    except ScriptError as error:
        print_error(str(error))
        raise typer.Exit(1) from error
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        json.dumps(document, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    packages = document["packages"]
    count = len(packages) if isinstance(packages, list) else 0
    print_info(
        f"{count - len(official)} community plugins, {len(official)} official packages"
    )
    print_success(f"Wrote {output}")


if __name__ == "__main__":
    app()
