"""The plugin list of the `spakky` command line, built from the packages themselves.

A package describes itself in a `spakky-plugin.toml` next to the module its
`spakky.plugins` entry point names. This module reads that file, reads the
environment variables off the settings classes in the package's sources, and
puts the two together as one entry of the list. The sources are parsed and
never imported, so the same code reads a package of this repository and a
wheel downloaded from PyPI.
"""

from __future__ import annotations

import ast
import configparser
import re
import tomllib
from collections.abc import Iterable, Mapping

from lib.errors import ScriptError

METADATA_FILE = "spakky-plugin.toml"
"""File a package describes itself in, next to its entry point module."""

ENTRY_POINT_GROUP = "spakky.plugins"
"""Entry point group the framework loads plugins from."""

SCHEMA_VERSION = 1
"""Version of the list and of `spakky-plugin.toml`; the command line ignores a list of another version."""

DISTRIBUTION_PREFIX = "spakky-"
"""What a short name leaves out of the distribution name (`spakky-redis` is `redis`)."""

OFFICIAL = "official"
"""Publisher of a package of this repository."""

COMMUNITY = "community"
"""Publisher of any other package."""

CORE_CATEGORY = "core"
"""Category of the packages under `core/`; a community package cannot claim it."""

OTHER_CATEGORY = "other"
"""Category of a plugin that names none."""

LANGUAGES = ("en", "ko")
"""Languages a text of the list is written in; `en` is the one every text has."""

_NAME = re.compile(r"^[a-z0-9]([a-z0-9._-]*[a-z0-9])?$")
_REQUIREMENT = re.compile(
    r"^[A-Za-z0-9]([A-Za-z0-9._-]*[A-Za-z0-9])?(\[[A-Za-z0-9._-]+(,[A-Za-z0-9._-]+)*\])?$"
)
_TOKEN = re.compile(r"^[a-z0-9]([a-z0-9-]*[a-z0-9])?$")
_VARIABLE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_SETTINGS_BASE = "BaseSettings"
_SETTINGS_CONFIG = "SettingsConfigDict"
_PREFIX_KEYWORD = "env_prefix"
_FIELD = "Field"
_DEFAULT_KEYWORDS = ("default", "default_factory")
_CLASS_VARIABLE = "ClassVar"
_KNOWN_KEYS = frozenset(
    {
        "schema",
        "category",
        "description",
        "needs_service",
        "core",
        "dependencies",
        "env",
        "env_note",
    }
)


class CatalogError(ScriptError):
    """Raised when a package's description of itself cannot go into the list."""

    def __init__(self, message: str) -> None:
        self.message = message
        super().__init__()


def normalized(name: str) -> str:
    """Return a distribution name as PyPI compares it (PEP 503)."""
    return re.sub(r"[-_.]+", "-", name).lower()


def short_name(distribution: str) -> str:
    """Return the name `spakky add` takes: the distribution name without `spakky-`."""
    name = normalized(distribution)
    return name.removeprefix(DISTRIBUTION_PREFIX) or name


def entry_point_modules(entry_points: str) -> list[str]:
    """Return the modules the `spakky.plugins` entry points of an `entry_points.txt` name.

    Args:
        entry_points: Text of `*.dist-info/entry_points.txt`.

    Returns:
        Dotted module names in the order of the file; empty for a package that is not a plugin.
    """
    parser = configparser.ConfigParser(delimiters=("=",), interpolation=None)
    parser.optionxform = str  # type: ignore[assignment, method-assign] - entry point names are case sensitive
    try:
        parser.read_string(entry_points)
    except configparser.Error:
        return []
    if not parser.has_section(ENTRY_POINT_GROUP):
        return []
    modules: list[str] = []
    for _, value in parser.items(ENTRY_POINT_GROUP):
        module = value.split(":", 1)[0].split("[", 1)[0].strip()
        if module and all(part.isidentifier() for part in module.split(".")):
            modules.append(module)
    return modules


def metadata_path(module: str) -> str:
    """Return where the metadata file of an entry point module is, from the import root."""
    return "/".join([*module.split(".")[:-1], METADATA_FILE])


def _name_of(expression: ast.expr) -> str | None:
    if isinstance(expression, ast.Name):
        return expression.id
    if isinstance(expression, ast.Attribute):
        return expression.attr
    return None


def _string_constants(modules: list[ast.Module]) -> dict[str, str]:
    constants: dict[str, str] = {}
    for statement in (statement for module in modules for statement in module.body):
        if isinstance(statement, ast.Assign) and statement.targets:
            target: ast.expr | None = statement.targets[0]
            value: ast.expr | None = statement.value
        elif isinstance(statement, ast.AnnAssign):
            target, value = statement.target, statement.value
        else:
            continue
        if (
            isinstance(target, ast.Name)
            and isinstance(value, ast.Constant)
            and isinstance(value.value, str)
        ):
            constants[target.id] = value.value
    return constants


def _env_prefix(class_: ast.ClassDef, constants: Mapping[str, str]) -> str | None:
    for statement in class_.body:
        if isinstance(statement, ast.Assign | ast.AnnAssign):
            value = statement.value
        else:
            continue
        if not isinstance(value, ast.Call) or _name_of(value.func) != _SETTINGS_CONFIG:
            continue
        for keyword in value.keywords:
            if keyword.arg != _PREFIX_KEYWORD:
                continue
            if isinstance(keyword.value, ast.Constant) and isinstance(
                keyword.value.value, str
            ):
                return keyword.value.value
            constant = _name_of(keyword.value)
            if constant is not None and constant in constants:
                return constants[constant]
            raise CatalogError(
                f"{class_.name}: env_prefix is neither a string nor a module constant"
            )
    return None


def _is_required(value: ast.expr | None) -> bool:
    if value is None:
        return True
    if isinstance(value, ast.Call) and _name_of(value.func) == _FIELD:
        if any(keyword.arg in _DEFAULT_KEYWORDS for keyword in value.keywords):
            return False
        return not value.args or (
            isinstance(value.args[0], ast.Constant) and value.args[0].value is Ellipsis
        )
    return False


def _is_class_variable(annotation: ast.expr) -> bool:
    if isinstance(annotation, ast.Subscript):
        return _name_of(annotation.value) == _CLASS_VARIABLE
    return _name_of(annotation) == _CLASS_VARIABLE


def settings_variables(sources: Iterable[str], strict: bool = True) -> dict[str, bool]:
    """Return the environment variables the settings classes in `sources` read.

    A settings class is a class whose body gives `SettingsConfigDict` an
    `env_prefix`. Each annotated field that is not a `ClassVar` is the variable
    `<env_prefix><FIELD>`, required when the field has no default.

    Args:
        sources: Texts of the Python files of one package.
        strict: Whether a file that does not parse, or a `BaseSettings` class
            without a readable `env_prefix`, is an error rather than skipped.

    Returns:
        Variable name to whether the package fails to start without it.

    Raises:
        CatalogError: With `strict`, for a source this function cannot read.
    """
    modules: list[ast.Module] = []
    for source in sources:
        try:
            modules.append(ast.parse(source))
        except (SyntaxError, ValueError) as error:
            if strict:
                raise CatalogError(f"a source file does not parse: {error}") from error
    constants = _string_constants(modules)
    variables: dict[str, bool] = {}
    for statement in (statement for module in modules for statement in module.body):
        if not isinstance(statement, ast.ClassDef):
            continue
        try:
            prefix = _env_prefix(statement, constants)
        except CatalogError:
            if strict:
                raise
            continue
        if prefix is None:
            settings = any(_name_of(base) == _SETTINGS_BASE for base in statement.bases)
            if settings and strict:
                raise CatalogError(
                    f"{statement.name}: a BaseSettings class without an env_prefix"
                )
            continue
        for field in statement.body:
            if (
                isinstance(field, ast.AnnAssign)
                and isinstance(field.target, ast.Name)
                and not _is_class_variable(field.annotation)
            ):
                variables[f"{prefix}{field.target.id.upper()}"] = _is_required(
                    field.value
                )
    return variables


def _printable(text: str) -> bool:
    return all(character.isprintable() for character in text)


def _text(value: object, where: str, strict: bool) -> dict[str, str]:
    """Return `{en, ko}` from a table of languages, or from a plain string as `en`."""
    if isinstance(value, str):
        value = {"en": value}
    if not isinstance(value, dict) or not isinstance(value.get("en"), str):
        raise CatalogError(f"{where}: needs a text with `en`")
    text: dict[str, str] = {}
    for language in LANGUAGES:
        words = value.get(language)
        if words is None:
            if strict:
                raise CatalogError(f"{where}: no `{language}` text")
            continue
        if not isinstance(words, str) or not words.strip() or not _printable(words):
            raise CatalogError(f"{where}: `{language}` is not one line of text")
        text[language] = words
    return text


def _lines(value: object, where: str, strict: bool) -> dict[str, list[str]]:
    if not isinstance(value, dict) or not isinstance(value.get("en"), list):
        raise CatalogError(f"{where}: needs lists of lines by language, with `en`")
    lines: dict[str, list[str]] = {}
    for language in LANGUAGES:
        words = value.get(language)
        if words is None:
            if strict:
                raise CatalogError(f"{where}: no `{language}` lines")
            continue
        if not isinstance(words, list) or not all(
            isinstance(line, str) and _printable(line) for line in words
        ):
            raise CatalogError(f"{where}: `{language}` is not a list of lines")
        lines[language] = list(words)
    return lines


def _names(value: object, where: str, pattern: re.Pattern[str]) -> list[str]:
    if not isinstance(value, list) or not all(
        isinstance(name, str) and pattern.match(name) for name in value
    ):
        raise CatalogError(f"{where}: not a list of package names")
    return list(value)


def minimal_entry(distribution: str, summary: str, publisher: str) -> dict[str, object]:
    """Return the entry of a plugin that ships no metadata file.

    Args:
        distribution: Distribution name.
        summary: `Summary` of its core metadata; may be empty.
        publisher: `official` or `community`.

    Raises:
        CatalogError: If the distribution name is not one `uv add` can be given.
    """
    package = normalized(distribution)
    if not _NAME.match(package):
        raise CatalogError(f"{distribution}: not a distribution name")
    words = " ".join(summary.split())
    description = words if words and _printable(words) else package
    return {
        "name": short_name(package),
        "package": package,
        "publisher": publisher,
        "category": OTHER_CATEGORY,
        "description": {"en": description},
        "core": [],
        "dependencies": [],
        "env": [],
    }


def package_entry(
    distribution: str,
    publisher: str,
    metadata: str,
    variables: Mapping[str, bool],
    strict: bool = True,
) -> dict[str, object]:
    """Return the entry of a package from its metadata file and its settings fields.

    Args:
        distribution: Distribution name (`spakky-redis`).
        publisher: `official` or `community`.
        metadata: Text of the package's `spakky-plugin.toml`.
        variables: What `settings_variables` read from the package's sources.
        strict: Whether every text needs every language and every variable of
            `env` has to be a settings field. Packages of this repository are
            read strictly; others only have to be safe to use.

    Raises:
        CatalogError: If the file is not a description this list can hold.
    """
    package = normalized(distribution)
    if not _NAME.match(package):
        raise CatalogError(f"{distribution}: not a distribution name")
    try:
        document = tomllib.loads(metadata)
    except tomllib.TOMLDecodeError as error:
        raise CatalogError(
            f"{package}: {METADATA_FILE} is not TOML: {error}"
        ) from error
    if document.get("schema") != SCHEMA_VERSION:
        raise CatalogError(
            f"{package}: {METADATA_FILE} needs `schema = {SCHEMA_VERSION}`"
        )
    unknown = sorted(set(document) - _KNOWN_KEYS)
    if unknown and strict:
        raise CatalogError(f"{package}: unknown keys {', '.join(unknown)}")

    category = document.get("category", OTHER_CATEGORY)
    if not isinstance(category, str) or not _TOKEN.match(category):
        raise CatalogError(f"{package}: `category` is not a lowercase name")
    if category == CORE_CATEGORY and publisher != OFFICIAL:
        category = OTHER_CATEGORY
    entry: dict[str, object] = {
        "name": short_name(package),
        "package": package,
        "publisher": publisher,
        "category": category,
        "description": _text(
            document.get("description"), f"{package}: description", strict
        ),
        "core": _names(document.get("core", []), f"{package}: core", _NAME),
        "dependencies": _names(
            document.get("dependencies", []), f"{package}: dependencies", _REQUIREMENT
        ),
    }
    service = document.get("needs_service")
    if service is not None:
        if not isinstance(service, str) or not _TOKEN.match(service):
            raise CatalogError(f"{package}: `needs_service` is not a lowercase name")
        entry["needs_service"] = service

    listed = document.get("env", [])
    if not isinstance(listed, list):
        raise CatalogError(f"{package}: `env` is not an array of tables")
    env: list[dict[str, object]] = []
    for variable in listed:
        name = variable.get("name") if isinstance(variable, dict) else None
        example = variable.get("example") if isinstance(variable, dict) else None
        if not isinstance(name, str) or not _VARIABLE.match(name):
            raise CatalogError(f"{package}: an `env` entry has no variable name")
        if not isinstance(example, str) or not _printable(example):
            raise CatalogError(f"{package}: {name} needs a one-line `example`")
        if any(known["name"] == name for known in env):
            raise CatalogError(f"{package}: {name} is listed twice")
        if name not in variables and strict:
            raise CatalogError(f"{package}: {name} is not a field of a settings class")
        env.append(
            {
                "name": name,
                "example": example,
                "required": variables.get(name, False),
                "set": variable.get("set") is True,
            }
        )
    if strict:
        missing = sorted(
            name
            for name, required in variables.items()
            if required and all(known["name"] != name for known in env)
        )
        if missing:
            raise CatalogError(
                f"{package}: {', '.join(missing)} has no default, so `env` needs an example for it"
            )
    entry["env"] = env
    if "env_note" in document:
        entry["env_note"] = _lines(document["env_note"], f"{package}: env_note", strict)
    return entry


def catalog_document(packages: Iterable[Mapping[str, object]]) -> dict[str, object]:
    """Return the list as it is written to JSON: the entries by distribution name."""
    return {
        "schema": SCHEMA_VERSION,
        "packages": sorted(packages, key=lambda entry: str(entry["package"])),
    }
