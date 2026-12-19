#!/usr/bin/env python3
"""Assert that the semantic validator reports what it should, and nothing worse.

Two fixture directories:

tests/semantic/   Each file is a YAML stream (DRF and/or CRF documents) that
                  is schema-valid but breaks one semantic rule. Its header
                  names every finding it must produce:

                      # expect-rule: retracted_by_resolves ERROR

                  The run fails if an expected (rule, severity) pair is not
                  reported against one of the fixture's own documents.

Every rule marked (semantic) in drf/spec/validation-rules.md must be named
by at least one fixture, so a rule cannot be documented without a test that
shows it firing.

tests/valid/      Each file must pass the schema and produce no ERROR or
                  WARNING finding against its own documents. These pin
                  behaviour that must keep working - deprecated spellings
                  that are still accepted, edge cases the format allows.

Fixtures are checked together with the repository's example corpus, so they
can reference its entities and decisions.

Usage:
    python3 scripts/test-semantics.py
"""

import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _semantics  # noqa: E402
from _common import REPO_ROOT, load_all, load_validators, pick_kind  # noqa: E402

SEMANTIC = REPO_ROOT / "tests/semantic"
VALID = REPO_ROOT / "tests/valid"
MARKER = "# expect-rule:"
RULES_DOC = REPO_ROOT / "drf/spec/validation-rules.md"

corpus_module = __import__("validate-semantics")


def load_fixture(path, validators):
    """Return ([(where, doc)], schema problems) for one fixture file."""
    rel = path.relative_to(REPO_ROOT)
    docs, problems = [], []
    with open(path, encoding="utf-8") as f:
        for index, doc in enumerate(load_all(f)):
            if doc is None:
                continue
            where = f"{rel} [doc {index}]"
            kind = pick_kind(doc)
            if kind is None:
                problems.append(f"{where}: neither drf_version nor crf_version")
                continue
            for error in validators[kind].iter_errors(doc):
                location = "/".join(str(p) for p in error.absolute_path) or "<root>"
                problems.append(f"{where} at {location}: {error.message[:160]}")
            docs.append((where, kind, doc))
    return docs, problems


def findings_for(docs, validators):
    drf, crf = corpus_module.load_corpus()
    for where, kind, doc in docs:
        (drf if kind == "drf" else crf).append((where, doc))
    rep = _semantics.run(drf, crf, validators["crf"])
    mine = {where for where, _, _ in docs}
    return [f for f in rep.findings if mine & set(f[2])]


def main() -> int:
    validators = load_validators()
    failures = checked = 0
    covered = set()

    for path in sorted(SEMANTIC.glob("*.yaml")):
        checked += 1
        rel = path.relative_to(REPO_ROOT)
        expected = []
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.startswith(MARKER):
                rule, _, severity = line[len(MARKER):].strip().partition(" ")
                expected.append((rule, severity.strip()))
                covered.add(rule)
        if not expected:
            print(f"FAIL  {rel}: no '{MARKER}' line")
            failures += 1
            continue
        docs, problems = load_fixture(path, validators)
        if problems:
            print(f"FAIL  {rel}: fixture must be schema-valid")
            for p in problems[:3]:
                print(f"          {p}")
            failures += 1
            continue
        found = {(rule, severity) for severity, rule, _, _ in findings_for(docs, validators)}
        missing = [e for e in expected if e not in found]
        if missing:
            print(f"FAIL  {rel}: expected {', '.join(f'{r} {s}' for r, s in missing)}")
            for rule, severity in sorted(found):
                print(f"          got: {rule} {severity}")
            failures += 1
        else:
            print(f"ok    {rel}")

    for path in sorted(p for p in VALID.iterdir() if p.suffix in {".yaml", ".json"}):
        checked += 1
        rel = path.relative_to(REPO_ROOT)
        docs, problems = load_fixture(path, validators)
        serious = [f for f in findings_for(docs, validators) if f[0] in {_semantics.ERROR, _semantics.WARNING}] \
            if not problems else []
        if problems or serious:
            print(f"FAIL  {rel}: must be valid with no ERROR or WARNING")
            for p in problems[:3]:
                print(f"          schema: {p}")
            for severity, rule, _, message in serious[:3]:
                print(f"          {severity} {rule}: {message[:140]}")
            failures += 1
        else:
            print(f"ok    {rel}")

    documented = set(re.findall(r"^RULE: ([a-z_]+) +\(semantic\)", RULES_DOC.read_text(encoding="utf-8"), re.M))
    for rule in sorted(documented - covered):
        print(f"FAIL  {rule}: marked (semantic) in validation-rules.md but no fixture expects it")
        failures += 1
    for rule in sorted(covered - documented):
        print(f"FAIL  {rule}: expected by a fixture but not a (semantic) rule in validation-rules.md")
        failures += 1

    print(
        f"\nChecked {checked} semantic and valid fixture(s): "
        f"{'all as expected' if failures == 0 else f'{failures} failure(s)'}"
    )
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
