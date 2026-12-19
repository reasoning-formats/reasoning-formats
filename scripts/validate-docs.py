#!/usr/bin/env python3
"""Validate the YAML embedded in Markdown documentation.

Documentation snippets drift out of sync with the schemas just as easily as
example files do, but nothing used to check them. Two classes of problem are
caught here:

1. Complete documents. Any fenced ``yaml`` block containing `drf_version:` or
   `crf_version:` at the top level is a full document and is validated against
   the corresponding schema.

2. Placeholder identifiers. Fragments cannot be schema-validated on their own,
   but a fragment that writes `context_id: "uuid-of-policy"` is still teaching
   readers something the schema rejects. Every `id`-shaped key in every fenced
   YAML block must carry a real UUID - except the two identifiers these formats
   define as slugs rather than UUIDs, `interventions[].id` and the
   `retracted_by` that references one, which must match the schema's slug
   pattern instead.

3. Context outputs. A `creates` payload must be a complete CRF entity, so every
   `entity_data` under a `creates` action - even inside a fragment - is
   validated against the CRF entity definition. A `decision:` provenance
   source must carry a real UUID, like any other identifier.

A block may opt out of every check with a `# doc-check: skip` comment on its
first line - use that only for deliberately abbreviated illustrations.

Usage:
    python3 scripts/validate-docs.py
"""

import re
import sys
import uuid
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _common import REPO_ROOT, load_all, load_validators, pick_kind  # noqa: E402

FENCE = re.compile(r"^```ya?ml[^\n]*\n(.*?)^```", re.S | re.M)
ID_KEYS = {"id", "context_id", "target_id", "entity_id"}
SKIP = "# doc-check: skip"

# Not every identifier in these formats is a UUID. `interventions[].id` is a
# free-form slug unique only within its document, and `retracted_by` points at
# one of those slugs, so both are checked against the schema's slug pattern
# instead. Checking them as UUIDs would make a realistic intervention
# impossible to write in prose.
SLUG = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
SLUG_ID_PARENTS = {"interventions"}
SLUG_KEYS = {"retracted_by"}


def iter_markdown():
    for path in sorted(REPO_ROOT.rglob("*.md")):
        if any(part in {".git", "node_modules"} for part in path.parts):
            continue
        yield path


def bad_ids(node, path="", parent=""):
    """Yield (json_pointer, value, expected) for malformed identifiers.

    `parent` is the key of the enclosing collection, which is what tells an
    intervention slug apart from a UUID-bearing `id` elsewhere.
    """
    if isinstance(node, dict):
        for key, value in node.items():
            here = f"{path}/{key}"
            if key in ID_KEYS and isinstance(value, str):
                if parent in SLUG_ID_PARENTS:
                    if not SLUG.match(value):
                        yield here, value, "an intervention slug"
                else:
                    try:
                        uuid.UUID(value)
                    except ValueError:
                        yield here, value, "a UUID"
            elif key == "source" and isinstance(value, str) and value.lower().startswith("decision:"):
                try:
                    uuid.UUID(value[len("decision:"):])
                except ValueError:
                    yield here, value, "'decision:' followed by a UUID"
            elif key in SLUG_KEYS and isinstance(value, str):
                if not SLUG.match(value):
                    yield here, value, "an intervention slug"
            elif not str(key).startswith("x_"):
                yield from bad_ids(value, here, key)
    elif isinstance(node, list):
        for i, item in enumerate(node):
            yield from bad_ids(item, f"{path}[{i}]", parent)


def created_entities(node):
    """Yield every entity_data carried by a `creates` context output."""
    if isinstance(node, dict):
        for out in node.get("context_outputs") or []:
            if isinstance(out, dict) and out.get("action") == "creates" and isinstance(out.get("entity_data"), dict):
                yield out["entity_data"]
        for value in node.values():
            yield from created_entities(value)
    elif isinstance(node, list):
        for item in node:
            yield from created_entities(item)


def main() -> int:
    validators = load_validators()
    errors = 0
    blocks = 0
    documents = 0

    for path in iter_markdown():
        rel = path.relative_to(REPO_ROOT)
        source = path.read_text(encoding="utf-8")
        for match in FENCE.finditer(source):
            body = match.group(1)
            line = source[: match.start()].count("\n") + 1
            if body.lstrip().startswith(SKIP):
                continue
            blocks += 1
            try:
                docs = [d for d in load_all(body) if d is not None]
            except yaml.YAMLError as exc:
                print(f"FAIL  {rel}:{line}: YAML parse error: {str(exc).splitlines()[0]}")
                errors += 1
                continue

            for doc in docs:
                for pointer, value, expected in bad_ids(doc):
                    print(
                        f"FAIL  {rel}:{line}: placeholder at {pointer or '<root>'} "
                        f"is not {expected}: {value!r}"
                    )
                    errors += 1

                version = (doc.get("drf_version") if isinstance(doc, dict) else None) \
                    or validators["crf"].schema["properties"]["crf_version"]["examples"][0]
                for entity in created_entities(doc):
                    for error in validators["crf"].iter_errors({"crf_version": version, "entity": entity}):
                        location = "/".join(str(p) for p in error.absolute_path)
                        print(f"FAIL  {rel}:{line}: creates payload at {location}: {error.message[:160]}")
                        errors += 1

                kind = pick_kind(doc)
                if kind is None:
                    continue
                documents += 1
                for error in validators[kind].iter_errors(doc):
                    location = "/".join(str(p) for p in error.absolute_path) or "<root>"
                    print(f"FAIL  {rel}:{line} at {location}: {error.message}")
                    errors += 1

    print(
        f"\nChecked {blocks} YAML block(s) in documentation "
        f"({documents} complete document(s)): "
        f"{'all valid' if errors == 0 else f'{errors} error(s)'}"
    )
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
