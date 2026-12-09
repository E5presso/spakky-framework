"""Tests for the scripts that build the plugin lists of the `spakky` command line."""

from __future__ import annotations

import hashlib
import io
import json
import sys
import zipfile
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parents[1]))

import build_plugin_catalog  # noqa: E402 - needs the scripts directory on sys.path
import collect_pypi_plugins  # noqa: E402 - needs the scripts directory on sys.path
import create_package  # noqa: E402 - needs the scripts directory on sys.path
from lib.config import WORKSPACE_ROOT  # noqa: E402 - needs the scripts directory on sys.path
from lib.plugin_catalog import (  # noqa: E402 - needs the scripts directory on sys.path
    COMMUNITY,
    OFFICIAL,
    CatalogError,
    entry_point_modules,
    metadata_path,
    minimal_entry,
    package_entry,
    settings_variables,
    short_name,
)
from lib.workspace import get_workspace_members  # noqa: E402 - needs the scripts directory on sys.path

SETTINGS = """
PREFIX = "ACME__"

class Plain:
    ignored: int

class AcmeConfig(BaseSettings):
    model_config: ClassVar[SettingsConfigDict] = SettingsConfigDict(env_prefix=PREFIX)
    LIMIT: ClassVar[int] = 5
    url: str
    size: int = LIMIT
    token: str = Field(min_length=1)
    name: str = Field(default="app")
    tags: list[str] = Field(default_factory=list)
"""

METADATA = """
schema = 1
category = "data"
needs_service = "acme"
core = ["spakky-data"]
dependencies = ["acme-driver[fast]"]

[description]
en = "Acme storage"
ko = "Acme 저장소"

[[env]]
name = "ACME__URL"
example = "acme://localhost"

[[env]]
name = "ACME__TOKEN"
example = "secret"

[[env]]
name = "ACME__NAME"
example = "app"
set = true
"""

ENTRY_POINTS = "[console_scripts]\nacme = acme.cli:main\n\n[spakky.plugins]\nspakky-acme = spakky_acme.main:initialize\n"


def wheel(files: dict[str, str]) -> bytes:
    """Return a wheel archive that holds `files`."""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name, text in files.items():
            archive.writestr(name, text)
    return buffer.getvalue()


def project_json(data: bytes, version: str = "1.2.0", **changes: object) -> bytes:
    """Return what PyPI's JSON API says about a project whose latest wheel is `data`."""
    file: dict[str, object] = {
        "packagetype": "bdist_wheel",
        "filename": f"spakky_acme-{version}-py3-none-any.whl",
        "url": f"https://files.pythonhosted.org/packages/spakky_acme-{version}-py3-none-any.whl",
        "size": len(data),
        "yanked": False,
        "digests": {"sha256": hashlib.sha256(data).hexdigest()},
    }
    file.update(changes)
    info = {"summary": "Acme for Spakky", "version": version, "classifiers": []}
    return json.dumps({"info": info, "urls": [file]}).encode()


class FakePyPI:
    """PyPI as a dictionary of URLs; records every URL that is asked for."""

    def __init__(self, pages: dict[str, bytes]) -> None:
        self.pages = pages
        self.asked: list[str] = []

    def __call__(self, url: str, accept: str | None, limit: int) -> bytes | None:
        self.asked.append(url)
        return self.pages.get(url)


def index(*projects: tuple[str, int]) -> bytes:
    """Return the simple index with these project names and serials."""
    listed = [{"name": name, "_last-serial": serial} for name, serial in projects]
    return json.dumps({"meta": {"api-version": "1.4"}, "projects": listed}).encode()


def test_settings_variables_expect_prefixed_fields_required_without_default() -> None:
    """Fields of a settings class are variables; only one without a default is required."""
    assert settings_variables([SETTINGS]) == {
        "ACME__URL": True,
        "ACME__SIZE": False,
        "ACME__TOKEN": True,
        "ACME__NAME": False,
        "ACME__TAGS": False,
    }


def test_settings_variables_settings_class_without_prefix_expect_error_only_when_strict() -> (
    None
):
    """A BaseSettings class the reader cannot name variables for fails a package of this repository."""
    source = "class Loose(BaseSettings):\n    url: str\n"

    with pytest.raises(CatalogError):
        settings_variables([source])
    assert settings_variables([source, "def (:"], strict=False) == {}


def test_entry_point_modules_expect_modules_of_the_plugin_group_only() -> None:
    """Only the `spakky.plugins` group names plugin modules."""
    assert entry_point_modules(ENTRY_POINTS) == ["spakky_acme.main"]
    assert entry_point_modules("[console_scripts]\nacme = acme.cli:main\n") == []
    assert entry_point_modules("not an ini file") == []
    assert (
        metadata_path("spakky.plugins.redis.main")
        == "spakky/plugins/redis/spakky-plugin.toml"
    )


def test_package_entry_expect_metadata_with_required_read_from_settings() -> None:
    """The entry joins the metadata file with what the settings classes say."""
    entry = package_entry(
        "Spakky_Acme", OFFICIAL, METADATA, settings_variables([SETTINGS])
    )

    assert entry["name"] == "acme"
    assert entry["package"] == "spakky-acme"
    assert entry["publisher"] == OFFICIAL
    assert entry["description"] == {"en": "Acme storage", "ko": "Acme 저장소"}
    assert entry["needs_service"] == "acme"
    assert entry["dependencies"] == ["acme-driver[fast]"]
    assert entry["env"] == [
        {
            "name": "ACME__URL",
            "example": "acme://localhost",
            "required": True,
            "set": False,
        },
        {"name": "ACME__TOKEN", "example": "secret", "required": True, "set": False},
        {"name": "ACME__NAME", "example": "app", "required": False, "set": True},
    ]


@pytest.mark.parametrize(
    ("before", "after"),
    [
        ('ko = "Acme 저장소"\n', ""),
        ('name = "ACME__TOKEN"', 'name = "ACME__MISSING"'),
        ('[[env]]\nname = "ACME__URL"\nexample = "acme://localhost"\n', ""),
        ("schema = 1", "schema = 2"),
        (
            'dependencies = ["acme-driver[fast]"]',
            'dependencies = ["acme @ https://example.test/a.whl"]',
        ),
        (
            'dependencies = ["acme-driver[fast]"]',
            'dependencies = ["--index-url=https://example.test"]',
        ),
        ('example = "secret"', 'example = "one\\nINJECTED=1"'),
        ('category = "data"', 'category = "Data Stores"'),
    ],
)
def test_package_entry_unusable_metadata_expect_error(before: str, after: str) -> None:
    """A text without Korean, an unknown or missing variable, and unsafe values are refused."""
    assert before in METADATA

    with pytest.raises(CatalogError):
        package_entry(
            "spakky-acme",
            OFFICIAL,
            METADATA.replace(before, after),
            settings_variables([SETTINGS]),
        )


def test_package_entry_community_expect_lenient_texts_and_no_core_category() -> None:
    """A community package may leave Korean out, and cannot put itself among the core packages."""
    metadata = 'schema = 1\ncategory = "core"\ndescription = "Acme storage"\n'

    entry = package_entry("spakky-acme", COMMUNITY, metadata, {}, strict=False)

    assert entry["category"] == "other"
    assert entry["description"] == {"en": "Acme storage"}


def test_minimal_entry_expect_summary_on_one_line_and_checked_name() -> None:
    """A plugin without a metadata file is described by its summary."""
    entry = minimal_entry("spakky-acme", "Acme\n for Spakky", COMMUNITY)

    assert entry["description"] == {"en": "Acme for Spakky"}
    assert entry["category"] == "other"
    assert short_name("acme-payments") == "acme-payments"
    with pytest.raises(CatalogError):
        minimal_entry("--upgrade", "", COMMUNITY)


def test_build_expect_every_listed_member_and_the_committed_file_up_to_date() -> None:
    """The committed built-in list is what the packages of the workspace say."""
    members = get_workspace_members()

    text = build_plugin_catalog.build(WORKSPACE_ROOT, members)

    packages = json.loads(text)["packages"]
    assert len(packages) == len(build_plugin_catalog.listed_members(members))
    assert all(package["publisher"] == OFFICIAL for package in packages)
    assert all(set(package["description"]) == {"en", "ko"} for package in packages)
    committed = (WORKSPACE_ROOT / build_plugin_catalog.BUILT_IN_LIST).read_text(
        encoding="utf-8"
    )
    assert committed == text, "run `uv run python scripts/build_plugin_catalog.py`"


def test_member_entry_member_without_metadata_file_expect_error(tmp_path: Path) -> None:
    """A package with an entry point and no metadata file next to its module fails the build."""
    member = tmp_path / "plugins" / "spakky-acme"
    (member / "src" / "spakky_acme").mkdir(parents=True)
    (member / "pyproject.toml").write_text(
        '[project]\nname = "spakky-acme"\n\n'
        '[project.entry-points."spakky.plugins"]\nspakky-acme = "spakky_acme.main:initialize"\n'
    )

    with pytest.raises(CatalogError):
        build_plugin_catalog.member_entry(tmp_path, "plugins/spakky-acme")

    (member / "src" / "spakky_acme" / "spakky-plugin.toml").write_text(METADATA)
    (member / "src" / "spakky_acme" / "config.py").write_text(SETTINGS)
    assert (
        build_plugin_catalog.member_entry(tmp_path, "plugins/spakky-acme")["name"]
        == "acme"
    )


def test_candidates_expect_prefixed_names_that_are_not_first_party() -> None:
    """Only `spakky-` projects this repository does not publish are candidates."""
    listed = index(
        ("Spakky_Acme", 7), ("spakky-redis", 3), ("spakky", 1), ("requests", 9)
    )

    assert collect_pypi_plugins.candidates(listed, {"spakky-redis"}) == {
        "spakky-acme": 7
    }
    with pytest.raises(CatalogError):
        collect_pypi_plugins.candidates(b"<html>", set())


def test_first_party_names_expect_workspace_members_and_extension_tools() -> None:
    """A name is first-party because a manifest of this repository declares it."""
    names = collect_pypi_plugins.first_party_names(
        WORKSPACE_ROOT, get_workspace_members()
    )

    assert {"spakky", "spakky-redis", "spakky-cli"} <= names


def test_wheel_entry_expect_plugin_only_with_entry_point() -> None:
    """A wheel is a plugin when it has a `spakky.plugins` entry point; its metadata file describes it."""
    plugin = wheel(
        {
            "spakky_acme/main.py": "def initialize(app): ...\n",
            "spakky_acme/config.py": SETTINGS,
            "spakky_acme/spakky-plugin.toml": METADATA,
            "spakky_acme-1.2.0.dist-info/entry_points.txt": ENTRY_POINTS,
        }
    )
    bare = wheel({"spakky_acme-1.2.0.dist-info/entry_points.txt": ENTRY_POINTS})
    lookalike = wheel(
        {"spakky_acme/main.py": "", "spakky_acme-1.2.0.dist-info/METADATA": ""}
    )

    entry = collect_pypi_plugins.wheel_entry(plugin, "spakky-acme", "Acme for Spakky")

    assert entry is not None
    assert entry["publisher"] == COMMUNITY
    assert entry["category"] == "data"
    assert [variable["required"] for variable in entry["env"]] == [True, True, False]  # type: ignore[union-attr] - env is a list of tables
    minimal = collect_pypi_plugins.wheel_entry(bare, "spakky-acme", "Acme for Spakky")
    assert minimal is not None
    assert minimal["description"] == {"en": "Acme for Spakky"}
    assert collect_pypi_plugins.wheel_entry(lookalike, "spakky-acme", "") is None
    assert collect_pypi_plugins.wheel_entry(b"not a zip", "spakky-acme", "") is None


def test_wheel_entry_broken_metadata_file_expect_minimal_entry() -> None:
    """A metadata file that cannot be used does not hide the plugin: its summary describes it."""
    plugin = wheel(
        {
            "spakky_acme/spakky-plugin.toml": METADATA.replace(
                '"acme-driver[fast]"', '"a @ https://example.test"'
            ),
            "spakky_acme-1.2.0.dist-info/entry_points.txt": ENTRY_POINTS,
        }
    )

    entry = collect_pypi_plugins.wheel_entry(plugin, "spakky-acme", "Acme for Spakky")

    assert entry is not None
    assert entry["dependencies"] == []
    assert entry["category"] == "other"


def test_latest_wheel_expect_none_for_inactive_yanked_large_or_foreign_files() -> None:
    """Only a wheel on PyPI's file host, within the size limit and not withdrawn, is read."""
    data = b"wheel"
    usable = json.loads(project_json(data))
    inactive = json.loads(project_json(data))
    inactive["info"]["classifiers"] = ["Development Status :: 7 - Inactive"]

    assert collect_pypi_plugins.latest_wheel(usable) is not None
    assert collect_pypi_plugins.latest_wheel(inactive) is None
    for changes in (
        {"yanked": True},
        {"size": collect_pypi_plugins.MAX_WHEEL_BYTES + 1},
        {"url": "https://example.test/spakky_acme.whl"},
        {"packagetype": "sdist"},
    ):
        assert (
            collect_pypi_plugins.latest_wheel(json.loads(project_json(data, **changes)))
            is None
        )


def test_collect_expect_official_entries_and_verified_community_plugins() -> None:
    """The list holds the official entries and each PyPI project whose wheel has the entry point."""
    plugin = wheel({"spakky_acme-1.2.0.dist-info/entry_points.txt": ENTRY_POINTS})
    lookalike = wheel({"spakky_fake/__init__.py": ""})
    pypi = FakePyPI(
        {
            "https://pypi.org/simple/": index(
                ("spakky-acme", 7),
                ("spakky-fake", 8),
                ("spakky-gone", 9),
                ("spakky-redis", 3),
            ),
            "https://pypi.org/pypi/spakky-acme/json": project_json(plugin),
            "https://files.pythonhosted.org/packages/spakky_acme-1.2.0-py3-none-any.whl": plugin,
            "https://pypi.org/pypi/spakky-fake/json": project_json(
                lookalike, version="0.1.0"
            ),
            "https://files.pythonhosted.org/packages/spakky_acme-0.1.0-py3-none-any.whl": lookalike,
        }
    )
    official = [minimal_entry("spakky-redis", "Redis", OFFICIAL)]

    document = collect_pypi_plugins.collect(pypi, official, {"spakky-redis"})

    packages = document["packages"]
    assert isinstance(packages, list)
    assert [(entry["package"], entry["publisher"]) for entry in packages] == [
        ("spakky-acme", COMMUNITY),
        ("spakky-redis", OFFICIAL),
    ]
    assert packages[0]["version"] == "1.2.0"
    assert packages[0]["serial"] == 7
    assert "https://pypi.org/pypi/spakky-redis/json" not in pypi.asked


def test_collect_wheel_with_another_digest_expect_left_out() -> None:
    """A wheel whose bytes are not the ones PyPI's API names is not read."""
    plugin = wheel({"spakky_acme-1.2.0.dist-info/entry_points.txt": ENTRY_POINTS})
    pypi = FakePyPI(
        {
            "https://pypi.org/simple/": index(("spakky-acme", 7)),
            "https://pypi.org/pypi/spakky-acme/json": project_json(plugin),
            "https://files.pythonhosted.org/packages/spakky_acme-1.2.0-py3-none-any.whl": plugin
            + b"x",
        }
    )

    assert collect_pypi_plugins.collect(pypi, [], set())["packages"] == []


def test_collect_wheel_that_breaks_the_parser_expect_that_project_left_out() -> None:
    """A wheel anyone uploaded must not stop the list: a source that overflows the parser leaves its project out."""
    broken = wheel(
        {
            "spakky_evil/main.py": "x = " + "-" * 200_000 + "1\n",
            "spakky_evil/spakky-plugin.toml": METADATA,
            "spakky_evil-1.0.0.dist-info/entry_points.txt": "[spakky.plugins]\nspakky-evil = spakky_evil.main:initialize\n",
        }
    )
    plugin = wheel({"spakky_acme-1.2.0.dist-info/entry_points.txt": ENTRY_POINTS})
    evil_json = json.loads(project_json(broken))
    evil_json["urls"][0]["url"] = (
        "https://files.pythonhosted.org/packages/spakky_evil-1.0.0-py3-none-any.whl"
    )
    evil_json["urls"][0]["filename"] = "spakky_evil-1.0.0-py3-none-any.whl"
    pypi = FakePyPI(
        {
            "https://pypi.org/simple/": index(("spakky-evil", 3), ("spakky-acme", 7)),
            "https://pypi.org/pypi/spakky-evil/json": json.dumps(evil_json).encode(),
            "https://files.pythonhosted.org/packages/spakky_evil-1.0.0-py3-none-any.whl": broken,
            "https://pypi.org/pypi/spakky-acme/json": project_json(plugin),
            "https://files.pythonhosted.org/packages/spakky_acme-1.2.0-py3-none-any.whl": plugin,
        }
    )

    packages = collect_pypi_plugins.collect(pypi, [], set())["packages"]

    assert [package["package"] for package in packages] == ["spakky-acme"]  # type: ignore[index, union-attr] - packages is a list of tables


def test_wheel_entry_many_sources_expect_reading_stops_at_the_byte_limit(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The sources of a package are read up to a total size, so a wheel of many large files is not read whole."""
    monkeypatch.setattr(collect_pypi_plugins, "MAX_SOURCE_BYTES", len(SETTINGS))
    files = {
        "spakky_acme/a_config.py": SETTINGS,
        "spakky_acme/b_more.py": "class Other(BaseSettings):\n    extra: str\n",
        "spakky_acme/spakky-plugin.toml": METADATA,
        "spakky_acme-1.2.0.dist-info/entry_points.txt": ENTRY_POINTS,
    }
    archive = zipfile.ZipFile(io.BytesIO(wheel(files)))

    sources = collect_pypi_plugins._sources(archive, sorted(files), "spakky_acme/")

    assert sources == [SETTINGS]


def test_collect_unchanged_serial_expect_previous_entry_without_requests() -> None:
    """A project PyPI has not changed since the last list is not asked about again."""
    kept = minimal_entry("spakky-acme", "Acme", COMMUNITY) | {
        "version": "1.0.0",
        "serial": 7,
    }
    pypi = FakePyPI({"https://pypi.org/simple/": index(("spakky-acme", 7))})

    document = collect_pypi_plugins.collect(
        pypi, [], set(), {"schema": 1, "packages": [kept]}
    )

    assert document["packages"] == [kept]
    assert pypi.asked == ["https://pypi.org/simple/"]


def test_collect_without_index_expect_error() -> None:
    """Without the simple index there is no list to write."""
    with pytest.raises(collect_pypi_plugins.FetchError):
        collect_pypi_plugins.collect(FakePyPI({}), [], set())


def test_fetch_from_pypi_other_host_expect_error_without_a_request() -> None:
    """Only PyPI's hosts are read, over HTTPS."""
    for url in (
        "https://example.test/simple/",
        "http://pypi.org/simple/",
        "file:///etc/hosts",
    ):
        with pytest.raises(collect_pypi_plugins.FetchError):
            collect_pypi_plugins.fetch_from_pypi(url, None, 10)


def test_community_of_expect_only_community_entries_of_this_schema() -> None:
    """Only the community entries of a list of the current schema are carried over."""
    kept = minimal_entry("spakky-acme", "Acme", COMMUNITY)
    official = minimal_entry("spakky-redis", "Redis", OFFICIAL)

    assert collect_pypi_plugins.community_of(
        {"schema": 1, "packages": [kept, official, "junk"]}
    ) == [kept]
    assert collect_pypi_plugins.community_of({"schema": 2, "packages": [kept]}) == []
    assert collect_pypi_plugins.community_of(None) == []


def test_generate_plugin_metadata_expect_file_the_list_takes_once_korean_is_written() -> (
    None
):
    """A new package's metadata file is valid, and unfinished until its Korean text is written."""
    written = create_package.generate_plugin_metadata(
        create_package.PackageType.PLUGIN, 'Acme "pay" plugin'
    )

    with pytest.raises(CatalogError):
        package_entry("spakky-acme", OFFICIAL, written, {})
    entry = package_entry(
        "spakky-acme", OFFICIAL, written.replace('ko = ""', 'ko = "Acme 결제"'), {}
    )
    assert entry["category"] == "other"
    assert entry["description"] == {"en": 'Acme "pay" plugin', "ko": "Acme 결제"}
