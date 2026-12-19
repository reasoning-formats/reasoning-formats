#!/usr/bin/env python3
"""Validate DRF and CRF documents: the schema, then every semantic rule.

This is the one command to run on your own files. Each path may be a file or
a directory (searched recursively for *.yaml, *.yml, and *.json); every
document in a multi-document stream is checked. Documents are told apart by
their `drf_version` / `crf_version` field, not by their file name. Inside a
directory, files that are neither (a JSON Schema, a CI config) are skipped; a
file named explicitly must be a DRF or CRF document.

--context names further files or directories that are loaded only so that
references can be resolved - typically the CRF graph your decisions validate
against. Problems inside context documents are not reported.

Exit status: 0 if nothing failed, 1 if any document is invalid (a schema
error or an ERROR rule) or, with --strict, if any WARNING was reported;
2 on a usage error.

Usage:
    python3 scripts/validate.py PATH [PATH ...] [--context DIR ...]
                                [--format text|json] [--strict] [--quiet]
                                [--severity RULE=LEVEL ...]

Examples:
    python3 scripts/validate.py decisions/ --context context/
    python3 scripts/validate.py my-decision.drf.yaml --format json

Requires the pinned tooling dependencies:
    pip install -r requirements-dev.txt
"""

import argparse
import json
import sys
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _semantics  # noqa: E402
from _common import load_all, load_validators, pick_kind  # noqa: E402

SUFFIXES = {".yaml", ".yml", ".json"}


def expand(paths):
    """Yield every candidate file under the given paths, in a stable order."""
    seen = set()
    for raw in paths:
        path = Path(raw)
        if path.is_dir():
            files = [(p, False) for p in sorted(path.rglob("*"))
                     if p.is_file() and p.suffix in SUFFIXES
                     and not any(part.startswith(".") for part in p.relative_to(path).parts)]
        elif path.is_file():
            files = [(path, True)]
        else:
            raise FileNotFoundError(raw)
        for f, explicit in files:
            key = f.resolve()
            if key not in seen:
                seen.add(key)
                yield f, explicit


class Run:
    def __init__(self, validators):
        self.validators = validators
        self.findings = []        # (severity, rule, [labels], message)
        self.locations = {}       # label -> {"file": ..., "document": ...}
        self.targets = set()      # labels of documents we report on
        self.skipped = 0          # files in a directory that are not DRF/CRF
        self.drf, self.crf = [], []

    def load(self, files, is_target):
        for path, explicit in files:
            try:
                with open(path, encoding="utf-8") as f:
                    docs = list(load_all(f))
            except (yaml.YAMLError, UnicodeDecodeError) as exc:
                if not explicit:
                    self.skipped += 1
                elif is_target:
                    label = str(path)
                    self.locations[label] = {"file": str(path), "document": None}
                    self.targets.add(label)
                    self.findings.append((_semantics.ERROR, "parse", [label],
                                          str(exc).splitlines()[0]))
                continue
            present = [(i, d) for i, d in enumerate(docs) if d is not None]
            if not explicit and not any(pick_kind(d) for _, d in present):
                self.skipped += 1
                continue
            for index, doc in present:
                label = str(path) if len(present) == 1 else f"{path} [doc {index}]"
                if label in self.locations:
                    continue
                self.locations[label] = {"file": str(path), "document": index}
                if is_target:
                    self.targets.add(label)
                kind = pick_kind(doc)
                if kind is None:
                    if is_target:
                        self.findings.append((_semantics.ERROR, "schema", [label],
                                              "<root>: neither 'drf_version' nor 'crf_version' is present"))
                    continue
                errors = sorted(self.validators[kind].iter_errors(doc), key=lambda e: list(e.absolute_path))
                if errors:
                    if is_target:
                        for e in errors:
                            location = "/".join(str(p) for p in e.absolute_path) or "<root>"
                            self.findings.append((_semantics.ERROR, "schema", [label],
                                                  f"{location}: {e.message}"))
                    continue
                (self.drf if kind == "drf" else self.crf).append((label, doc))

    def semantics(self, overrides):
        rep = _semantics.run(self.drf, self.crf, self.validators["crf"], overrides=overrides)
        for severity, rule, where, message in rep.findings:
            if self.targets & set(where) or where == ("corpus",):
                self.findings.append((severity, rule, list(where), message))

    def count(self, severity):
        return sum(1 for f in self.findings if f[0] == severity)


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__.splitlines()[0],
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="\n".join(__doc__.splitlines()[2:15]))
    parser.add_argument("paths", nargs="+", metavar="PATH", help="files or directories to validate")
    parser.add_argument("--context", action="append", default=[], metavar="PATH",
                        help="documents to resolve references against, not reported on (repeatable)")
    parser.add_argument("--format", choices=("text", "json"), default="text")
    parser.add_argument("--strict", action="store_true", help="fail on WARNING findings too")
    parser.add_argument("--quiet", action="store_true", help="omit ADVISORY findings")
    parser.add_argument("--severity", action="append", metavar="RULE=LEVEL",
                        help="change a non-ERROR rule's severity: WARNING, ADVISORY, or OFF (repeatable)")
    args = parser.parse_args()

    try:
        overrides = _semantics.parse_overrides(args.severity)
        targets = list(expand(args.paths))
        context = list(expand(args.context))
    except ValueError as exc:
        parser.error(str(exc))
    except FileNotFoundError as exc:
        parser.error(f"no such file or directory: {exc}")

    run = Run(load_validators())
    run.load(targets, is_target=True)
    run.load(context, is_target=False)
    run.semantics(overrides)

    findings = sorted(run.findings, key=lambda f: (_semantics.ORDER[f[0]], f[2], f[1]))
    if args.quiet:
        findings = [f for f in findings if f[0] != _semantics.ADVISORY]
    errors, warnings, advisories = (run.count(s) for s in _semantics.SEVERITIES)
    failed = bool(errors) or (args.strict and bool(warnings))

    if args.format == "json":
        json.dump({
            "ok": not failed,
            "documents": len(run.targets),
            "skipped_files": run.skipped,
            "counts": {"error": errors, "warning": warnings, "advisory": advisories},
            "findings": [
                {
                    "severity": severity,
                    "rule": rule,
                    "locations": [run.locations.get(w, {"file": w, "document": None}) for w in where],
                    "message": message,
                }
                for severity, rule, where, message in findings
            ],
        }, sys.stdout, indent=2)
        print()
    else:
        for severity, rule, where, message in findings:
            print(f"{severity:8s} {rule:38s} {', '.join(where)}\n         {message}")
        print(
            f"\nChecked {len(run.targets)} document(s) in {len(targets) - run.skipped} file(s)"
            f"{f' against {len(context)} context file(s)' if context else ''}: "
            f"{errors} error(s), {warnings} warning(s), {advisories} advisory item(s)"
        )
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
