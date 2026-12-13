#!/usr/bin/env python3
"""Compare two delimited exports by stable key, without copying field values to the report."""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import sys
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

VERSION = "1.1.0"
DELIMITERS = {"comma": ",", "semicolon": ";", "tab": "\t", "pipe": "|"}


class InvalidExport(ValueError):
    """Errors that are safe to show without echoing cell contents or file paths."""


@dataclass
class Table:
    fields: list[str]
    records: dict[tuple[str, ...], tuple[int, list[str]]]
    blank_lines: int
    digest: str | None = None


class _HashReader(io.RawIOBase):
    """Observe exactly the bytes handed to the decoder, even with mixed newlines."""
    def __init__(self, stream):
        super().__init__()
        self.stream = stream
        self.digest = hashlib.sha256()

    def readable(self):
        return True

    def readinto(self, buffer):
        size = self.stream.readinto(buffer)
        if size:
            self.digest.update(memoryview(buffer)[:size])
        return size


def read_table(path: Path, keys: list[str], sep: str, label: str, *, evidence=False) -> Table:
    """Preserve literal cell contents. Locations are 1-based physical line numbers."""
    try:
        with path.open("rb", buffering=0) as source:
            raw = _HashReader(source) if evidence else source
            with io.TextIOWrapper(io.BufferedReader(raw), encoding="utf-8-sig", newline="") as handle:
                return _parse(handle, keys, sep, label, raw if evidence else None)
    except UnicodeError:
        raise InvalidExport(f"{label} must be UTF-8 text") from None
    except OSError:
        raise InvalidExport(f"{label} could not be opened or read") from None


def _parse(handle, keys, sep, label, witness):
    try:
        reader = csv.reader(handle, delimiter=sep, strict=True)
        fields = next(reader, [])
        if not fields or any(not name.strip() for name in fields):
            raise InvalidExport(f"{label} needs a nonempty header for each column")
        if len(set(fields)) != len(fields):
            raise InvalidExport(f"{label} contains duplicate column names")
        if any(k not in fields for k in keys):
            raise InvalidExport(f"{label} is missing a requested key column")
        indices = [fields.index(k) for k in keys]
        records = {}
        blanks = 0
        while True:
            line = reader.line_num + 1
            cells = next(reader, None)
            if cells is None:
                break
            if not cells:
                blanks += 1
                continue
            if len(cells) != len(fields):
                raise InvalidExport(
                    f"{label} line {line} has {len(cells)} fields, expected {len(fields)}"
                )
            key = tuple(cells[i] for i in indices)
            if any(not part.strip() for part in key):
                raise InvalidExport(f"{label} line {line} has a blank key component")
            if key in records:
                first = records[key][0]
                raise InvalidExport(f"{label} lines {first} and {line} have the same key")
            records[key] = (line, cells)
        return Table(fields, records, blanks, witness.digest.hexdigest() if witness else None)
    except csv.Error:
        raise InvalidExport(
            f"{label} could not be parsed near line {reader.line_num}. Check quoting and field size"
        ) from None


def compare(before: Path, after: Path, keys: list[str], *, sep: str = ",",
            examples: int = 3, show_headers: bool = False, evidence: bool = False) -> dict:
    """Return a deterministic JSON-ready receipt. Never include key values."""
    if not keys or len(keys) != len(set(keys)) or any(not k.strip() for k in keys):
        raise InvalidExport("Choose one or more distinct key columns")
    if not 0 <= examples <= 50:
        raise InvalidExport("Use a sample limit from 0 through 50")
    if sep not in DELIMITERS.values():
        raise InvalidExport("Unknown delimiter")
    left = read_table(before, keys, sep, "Before", evidence=evidence)
    right = read_table(after, keys, sep, "After", evidence=evidence)
    old, new = left.records, right.records
    lpos = {name: i for i, name in enumerate(left.fields)}
    rpos = {name: i for i, name in enumerate(right.fields)}
    shared = [n for n in left.fields if n in rpos]
    checked = [(lpos[n], rpos[n], n) for n in shared if n not in keys]
    counts, cleared = Counter(), Counter()
    samples = {"removed": [], "added": [], "changed": []}
    changes = removed = added = 0
    prior_line = 0
    order_changed = False

    def ref(name, positions):
        result = {"column": positions[name] + 1}
        if show_headers:
            result["name"] = name
        return result

    for key, (start, a) in old.items():
        if key not in new:
            removed += 1
            if len(samples["removed"]) < examples:
                samples["removed"].append(start)
            continue
        end, b = new[key]
        if end < prior_line:
            order_changed = True
        prior_line = end
        changed_cols = []
        for i, j, name in checked:
            if a[i] == b[j]:
                continue
            counts[name] += 1
            if a[i] and not b[j]:
                cleared[name] += 1
            changed_cols.append(i + 1)
        if changed_cols:
            changes += 1
            if len(samples["changed"]) < examples:
                samples["changed"].append({"before_line": start, "after_line": end,
                                           "before_columns": changed_cols})
    for key, (start, _) in new.items():
        if key not in old:
            added += 1
            if len(samples["added"]) < examples:
                samples["added"].append(start)

    cols = {
        "removed": [ref(n, lpos) for n in left.fields if n not in rpos],
        "added": [ref(n, rpos) for n in right.fields if n not in lpos],
        "shared_reordered": shared != [n for n in right.fields if n in lpos],
        "changes": [
            {**ref(n, lpos), "after_column": j + 1, "changed": counts[n], "cleared": cleared[n]}
            for _, j, n in checked if counts[n]
        ],
    }
    rows = {"before": len(old), "after": len(new), "removed": removed, "added": added,
            "changed": changes, "unchanged": len(old) - removed - changes,
            "shared_reordered": order_changed}
    result = {
        "version": VERSION, "different": bool(removed or added or changes or order_changed
                                               or cols["removed"] or cols["added"]
                                               or cols["shared_reordered"]),
        "rows": rows, "columns": cols, "cells": {"changed": sum(counts.values()),
                                                 "cleared": sum(cleared.values())},
        "ignored_blank_lines": {"before": left.blank_lines, "after": right.blank_lines},
        "sample_lines": samples,
    }
    if evidence:
        result["evidence"] = {
            "sha256": {"before": left.digest, "after": right.digest},
            "key_columns": [{"before": lpos[n] + 1, "after": rpos[n] + 1} for n in keys],
            "key_rule": "exact-text-v1",
            "delimiter": next(k for k, value in DELIMITERS.items() if value == sep),
            "examples": examples, "show_headers": show_headers,
        }
    return result


def readable(receipt: dict) -> str:
    r, c, v = receipt["rows"], receipt["columns"], receipt["cells"]
    samples = receipt["sample_lines"]
    ignored = receipt["ignored_blank_lines"]
    lines = ["CSV change receipt", "------------------",
             f"Rows      {r['before']} before, {r['after']} after",
             f"Keys      {r['removed']} removed, {r['added']} added",
             f"Matched   {r['changed']} changed, {r['unchanged']} unchanged",
             f"Cells     {v['changed']} changed, {v['cleared']} cleared",
             f"Columns   {len(c['removed'])} removed, {len(c['added'])} added"]
    if r["shared_reordered"]:
        lines.append("Matched rows changed order.")
    if c["shared_reordered"]:
        lines.append("Shared columns changed order.")
    if any(ignored.values()):
        lines.append(f"Ignored empty lines   {ignored['before']} before, {ignored['after']} after")
    if "evidence" in receipt:
        e = receipt["evidence"]
        columns = ", ".join(f"{k['before']} -> {k['after']}" for k in e["key_columns"])
        lines.extend([f"Compare   {receipt['version']}, {e['key_rule']}, {e['delimiter']}",
                      f"Options   examples {e['examples']}, show headers {e['show_headers']}",
                      f"Key columns (before -> after)   {columns}",
                      f"Before SHA-256   {e['sha256']['before']}",
                      f"After SHA-256    {e['sha256']['after']}"])
    for kind in ("removed", "added", "changes"):
        for col in c[kind]:
            where = "After" if kind == "added" else "Before"
            label = " " + ascii(col["name"]) if "name" in col else ""
            lead = f"{where} column {col['column']}{label}"
            if kind == "changes":
                lines.append(f"{lead} -> after column {col['after_column']}   "
                             f"{col['changed']} changed, {col['cleared']} cleared")
            else:
                lines.append(f"{lead}   {kind}")
    if any(samples.values()):
        lines.extend(["", "Example locations (physical lines, starting at 1)"])
        for tag, side in [("removed", "Before"), ("added", "After")]:
            if samples[tag]:
                lines.append(f"{side} lines {', '.join(map(str, samples[tag]))}   {tag}")
        for ex in samples["changed"]:
            columns = ", ".join(map(str, ex["before_columns"]))
            lines.append(f"Before line {ex['before_line']} -> after line {ex['after_line']}"
                         f"   changed before columns {columns}")
    return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("before", type=Path)
    parser.add_argument("after", type=Path)
    parser.add_argument("--key", required=True, action="append", help="Header name. Repeat for a composite key.")
    parser.add_argument("--delimiter", choices=DELIMITERS, default="comma")
    parser.add_argument("--examples", type=int, default=3, help="Examples per change type, 0 to 50.")
    parser.add_argument("--show-headers", action="store_true", help="Include changed, added and removed field names.")
    parser.add_argument("--json", action="store_true", help="Print a JSON receipt.")
    parser.add_argument("--evidence", action="store_true",
                        help="Include raw SHA-256 hashes, key column positions and comparison settings.")
    parser.add_argument("--fail-on-change", action="store_true", help="Exit 1 if data, columns or order differ.")
    parser.add_argument("--version", action="version", version=VERSION)
    args = parser.parse_args(argv)
    try:
        result = compare(args.before, args.after, args.key, sep=DELIMITERS[args.delimiter],
                         examples=args.examples, show_headers=args.show_headers, evidence=args.evidence)
    except InvalidExport as err:
        print(f"Cannot compare. {err}.", file=sys.stderr)
        return 2
    print(json.dumps(result, indent=2) if args.json else readable(result))
    return int(args.fail_on_change and result["different"])


if __name__ == "__main__":
    sys.exit(main())
