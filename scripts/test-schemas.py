#!/usr/bin/env python3
"""Assert that the schemas REJECT the documents in tests/invalid/.

scripts/validate-examples.py proves that valid documents are accepted. On its
own that is a weak guarantee: a schema that had lost its `required` lists, or
its `additionalProperties: false`, would still pass. These fixtures pin the
rejections, so loosening a schema by accident fails the build.

Each fixture is a single YAML document whose first line declares the substring
its rejection message must contain, and whose second line declares where in
the document that error must be reported:

    # expect: 'provenance' is a required property
    # path: entity

The path is the error's location as `a/b/0/c`, or `<root>`. Matching both the
message and the location means a fixture cannot keep passing because some
*other* defect in it happens to produce a similar message.

Usage:
    python3 scripts/test-schemas.py

Requires the pinned tooling dependencies:
    pip install -r requirements-dev.txt
"""

import sys
from pathlib import Path


sys.path.insert(0, str(Path(__file__).resolve().parent))
import _semantics  # noqa: E402
from _common import REPO_ROOT, SCHEMAS, load_all, load_validators, pick_kind  # noqa: E402

FIXTURES = REPO_ROOT / "tests/invalid"
MARKER = "# expect:"
PATH_MARKER = "# path:"


def enum_drift():
    """Vocabularies that the two schemas and the semantic validator share.

    DRF names CRF entity types in two places, and the semantic validator
    carries the CRF relationship inverses and the DRF relationship directions.
    Adding a value to one copy and not the others would pass every other check.
    """
    import json

    drf = json.loads(SCHEMAS["drf"].read_text(encoding="utf-8"))
    crf = json.loads(SCHEMAS["crf"].read_text(encoding="utf-8"))
    cv = drf["properties"]["context_validation"]["properties"]
    entity_types = {
        "CRF entity.type": crf["properties"]["entity"]["properties"]["type"]["enum"],
        "DRF context_refs[].context_type": cv["context_refs"]["items"]["properties"]["context_type"]["enum"],
        "DRF context_outputs[].entity_type": cv["context_outputs"]["items"]["properties"]["entity_type"]["enum"],
    }
    problems = []
    reference = set(entity_types["CRF entity.type"])
    for name, values in entity_types.items():
        if set(values) != reference:
            problems.append(f"{name} {sorted(values)} differs from CRF entity.type {sorted(reference)}")

    crf_rel = set(crf["properties"]["entity"]["properties"]["relationships"]["items"]["properties"]["type"]["enum"])
    if crf_rel != set(_semantics.INVERSE):
        problems.append(f"CRF relationship types {sorted(crf_rel)} differ from the inverse table "
                        f"in scripts/_semantics.py {sorted(_semantics.INVERSE)}")
    drf_rel = set(drf["properties"]["decision"]["properties"]["related_decisions"]["items"]["properties"]["relationship"]["enum"])
    directed = set(_semantics.DECISION_EDGES) | {"related_to", "conflicts_with"}
    if drf_rel != directed:
        problems.append(f"DRF relationship types {sorted(drf_rel)} differ from those scripts/_semantics.py "
                        f"knows {sorted(directed)}")
    return problems


def main() -> int:
    validators = load_validators()
    drift = enum_drift()
    for problem in drift:
        print(f"FAIL  shared vocabulary: {problem}")
    paths = sorted(FIXTURES.glob("*.yaml"))
    if not paths:
        print(f"FAIL  no fixtures found in {FIXTURES.relative_to(REPO_ROOT)}")
        return 1

    failures = 0
    for path in paths:
        rel = path.relative_to(REPO_ROOT)
        text = path.read_text(encoding="utf-8")
        first = text.splitlines()[0].strip()
        if not first.startswith(MARKER):
            print(f"FAIL  {rel}: first line must start with {MARKER!r}")
            failures += 1
            continue
        expected = first[len(MARKER):].strip()
        second = (text.splitlines()[1:2] or [""])[0].strip()
        if not second.startswith(PATH_MARKER):
            print(f"FAIL  {rel}: second line must start with {PATH_MARKER!r}")
            failures += 1
            continue
        expected_path = second[len(PATH_MARKER):].strip()

        doc = next((d for d in load_all(text) if d is not None), None)
        kind = pick_kind(doc)
        if kind is None:
            print(f"FAIL  {rel}: fixture has neither drf_version nor crf_version")
            failures += 1
            continue

        errors = [
            ("/".join(str(p) for p in e.absolute_path) or "<root>", e.message)
            for e in validators[kind].iter_errors(doc)
        ]
        if not errors:
            print(f"FAIL  {rel}: expected rejection ({expected!r}) but the document validated")
            failures += 1
        elif not any(expected in m and p == expected_path for p, m in errors):
            print(f"FAIL  {rel}: rejected, but no error at {expected_path!r} contained {expected!r}")
            for p, m in errors[:3]:
                print(f"          got at {p}: {m[:160]}")
            failures += 1
        else:
            print(f"ok    {rel}")

    print(
        f"\nChecked {len(paths)} rejection fixture(s): "
        f"{'all rejected as expected' if failures == 0 else f'{failures} failure(s)'}"
    )
    return 1 if failures or drift else 0


if __name__ == "__main__":
    sys.exit(main())
