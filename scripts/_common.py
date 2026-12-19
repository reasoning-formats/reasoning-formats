"""Shared helpers for the repository validation scripts."""

import json
import sys
from pathlib import Path

import yaml
from jsonschema import Draft7Validator, FormatChecker

REPO_ROOT = Path(__file__).resolve().parent.parent

EXAMPLE_GLOBS = (
    "drf/examples/*.yaml",
    "crf/examples/*.yaml",
    "integration/examples/*.yaml",
)

SCHEMAS = {
    "drf": REPO_ROOT / "drf/schema/drf-schema.json",
    "crf": REPO_ROOT / "crf/schema/crf-schema.json",
}


def require_datetime_format_checker() -> FormatChecker:
    """Return a FormatChecker, refusing to run if date-time support is absent.

    `jsonschema` only registers the "date-time" format when the optional
    `rfc3339-validator` package is installed. Without it every date-time
    assertion in both schemas is silently skipped, so a validation run that
    reports success proves far less than it appears to.
    """
    checker = FormatChecker()
    missing = [f for f in ("date-time", "date", "uuid", "email") if f not in checker.checkers]
    if missing:
        sys.stderr.write(
            "ERROR: the installed jsonschema cannot check these formats: "
            f"{', '.join(missing)}.\n"
            "       Timestamps would be silently accepted. Install the pinned\n"
            "       tooling dependencies first:\n\n"
            "           pip install -r requirements-dev.txt\n\n"
        )
        raise SystemExit(2)
    return checker


def load_validators() -> dict:
    checker = require_datetime_format_checker()
    validators = {}
    for name, path in SCHEMAS.items():
        with open(path, encoding="utf-8") as f:
            schema = json.load(f)
        Draft7Validator.check_schema(schema)
        validators[name] = Draft7Validator(schema, format_checker=checker)
    return validators


def pick_kind(doc) -> str | None:
    """Return 'drf', 'crf', or None for a parsed document."""
    if not isinstance(doc, dict):
        return None
    if "drf_version" in doc:
        return "drf"
    if "crf_version" in doc:
        return "crf"
    return None


class Yaml12Loader(yaml.SafeLoader):
    """A safe loader that types plain scalars the way YAML 1.2 does.

    DRF and CRF documents are JSON data (see "Data Model" in the DRF
    specification). PyYAML implements YAML 1.1, under which an unquoted
    `yes`, `no`, `on`, or `off` is a boolean and an unquoted timestamp is a
    datetime object - so the same document would validate differently here
    than in any YAML 1.2 tool. This loader applies the YAML 1.2 core schema
    instead: only true/false are booleans, only null/~ is null, integers are
    decimal (or 0o/0x), and timestamps stay strings.
    """


Yaml12Loader.yaml_implicit_resolvers = {
    key: [(tag, regexp) for tag, regexp in resolvers
          if tag == "tag:yaml.org,2002:merge"]
    for key, resolvers in yaml.SafeLoader.yaml_implicit_resolvers.items()
}
for _tag, _pattern, _first in (
    ("tag:yaml.org,2002:bool", r"^(?:true|True|TRUE|false|False|FALSE)$", "tTfF"),
    ("tag:yaml.org,2002:null", r"^(?:~|null|Null|NULL|)$", ["~", "n", "N", ""]),
    ("tag:yaml.org,2002:int", r"^(?:[-+]?[0-9]+|0o[0-7]+|0x[0-9a-fA-F]+)$", "-+0123456789"),
    ("tag:yaml.org,2002:float",
     r"^(?:[-+]?(?:\.[0-9]+|[0-9]+(?:\.[0-9]*)?)(?:[eE][-+]?[0-9]+)?|[-+]?\.(?:inf|Inf|INF)|\.(?:nan|NaN|NAN))$",
     "-+.0123456789"),
):
    Yaml12Loader.add_implicit_resolver(_tag, __import__("re").compile(_pattern), list(_first))


def _construct_int(loader, node):
    value = loader.construct_scalar(node)
    if value.startswith("0o"):
        return int(value[2:], 8)
    if value.startswith("0x"):
        return int(value[2:], 16)
    return int(value, 10)


Yaml12Loader.add_constructor("tag:yaml.org,2002:int", _construct_int)


def load_all(stream):
    """Parse every document in a YAML (or JSON) stream as YAML 1.2 core."""
    return yaml.load_all(stream, Loader=Yaml12Loader)


def iter_example_docs():
    """Yield (relative_path, doc_index, document) for every example document."""
    for pattern in EXAMPLE_GLOBS:
        for path in sorted(REPO_ROOT.glob(pattern)):
            rel = path.relative_to(REPO_ROOT)
            with open(path, encoding="utf-8") as f:
                for index, doc in enumerate(load_all(f)):
                    if doc is not None:
                        yield rel, index, doc
