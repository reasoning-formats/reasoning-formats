#!/usr/bin/env python3
"""Check the semantic rules in drf/spec/validation-rules.md across all examples.

JSON Schema validates the shape of a single document. These are the rules it
cannot express: cross-document reference integrity, temporal ordering, identifier
uniqueness, acyclicity, the context write path, and the advisory DRF-to-CRF
consistency checks. The rules themselves live in scripts/_semantics.py; this
script runs them over the repository's example corpus. To check your own
files, use scripts/validate.py.

Severity follows the table in validation-rules.md:

    ERROR     document is invalid                  -> always fails the run
    WARNING   valid but problematic                -> fails only with --strict
    ADVISORY  best-practice recommendation         -> reported, never fails

Usage:
    python3 scripts/validate-semantics.py [--strict] [--quiet] [--severity RULE=LEVEL ...]

Requires the pinned tooling dependencies:
    pip install -r requirements-dev.txt
"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _semantics  # noqa: E402
from _common import iter_example_docs, load_validators, pick_kind  # noqa: E402


def load_corpus():
    drf, crf = [], []
    for rel, index, doc in iter_example_docs():
        where = f"{rel}" if index == 0 else f"{rel} [doc {index}]"
        kind = pick_kind(doc)
        if kind == "drf":
            drf.append((where, doc))
        elif kind == "crf":
            crf.append((where, doc))
    return drf, crf


def print_report(rep, quiet=False, out=sys.stdout):
    for severity, rule, where, message in rep.sorted():
        if severity == _semantics.ADVISORY and quiet:
            continue
        print(f"{severity:8s} {rule:38s} {', '.join(where)}\n         {message}", file=out)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--strict", action="store_true",
                        help="treat WARNING findings as failures")
    parser.add_argument("--quiet", action="store_true",
                        help="hide ADVISORY findings")
    parser.add_argument("--severity", action="append", metavar="RULE=LEVEL",
                        help="change a non-ERROR rule's severity: WARNING, ADVISORY, or OFF (repeatable)")
    args = parser.parse_args()

    try:
        overrides = _semantics.parse_overrides(args.severity)
    except ValueError as exc:
        parser.error(str(exc))

    validators = load_validators()
    drf, crf = load_corpus()
    rep = _semantics.run(drf, crf, validators["crf"], overrides=overrides)
    print_report(rep, quiet=args.quiet)

    errors, warnings, advisories = (rep.count(s) for s in _semantics.SEVERITIES)
    print(
        f"\nChecked {len(drf)} DRF and {len(crf)} CRF document(s): "
        f"{errors} error(s), {warnings} warning(s), {advisories} advisory item(s)"
    )
    if errors:
        return 1
    if warnings and args.strict:
        print("Failing because --strict treats warnings as errors.")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
