#!/usr/bin/env python3
"""Row-shape + consumer-visibility probe for machine-readable markdown tables.

A table row can look fine to a human, to `diff` and to `grep`, yet be INVISIBLE to
the script that parses it: one extra leading '|' slices out an empty first column,
and a consumer filtering on `line.startswith("| X")` skips the row silently -- no
error, no warning, the row's status simply never updates again.

This probe checks both halves at once: the row's shape, and whether the consumer's
own parser still recovers it. Use it after any edit to such a file, and in the
acceptance list of any card that edits one.

    python3 assert_table_row.py <file.md> --row 21
    python3 assert_table_row.py <file.md> --row 21 --consumer ~/x/reconcile.py --expect-id Q2

Exit 0 = every check passed, 1 = at least one failed. Every number it reasoned
from is printed, so the output can be pasted straight into a card handoff.
"""
import argparse
import importlib.util
import inspect
import re
import sys


def load_module(path):
    spec = importlib.util.spec_from_file_location("consumer", path)
    mod = importlib.util.module_from_spec(spec)
    try:
        spec.loader.exec_module(mod)
    except SystemExit:  # most CLI scripts call sys.exit on import
        pass
    return mod


def is_parser(fn):
    """A row parser: a plain function whose body filters lines by a leading pipe."""
    if not inspect.isfunction(fn) or fn.__module__ != "consumer":
        return False
    src = inspect.getsource(fn)
    return "startswith" in src and "|" in src


def find_parser(mod, wanted):
    if wanted:
        fn = getattr(mod, wanted, None)
        return (wanted, fn) if callable(fn) else (None, None)
    candidates = [(n, f) for n, f in vars(mod).items() if is_parser(f)]
    # Prefer an explicit "parse_rows"; otherwise take the first candidate.
    for n, f in candidates:
        if n.startswith("parse"):
            return n, f
    return candidates[0] if candidates else (None, None)


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("file", help="the machine-readable markdown file")
    ap.add_argument("--row", type=int, required=True,
                    help="1-indexed line number of the row to check")
    ap.add_argument("--consumer", help="script that parses this file")
    ap.add_argument("--func", help="parser function name inside --consumer")
    ap.add_argument("--expect-id", help="cell[0] the consumer must recover, e.g. Q2")
    ap.add_argument("--header-prefix", default="| id",
                    help="start of the header row (default '| id')")
    args = ap.parse_args()

    with open(args.file, encoding="utf-8") as fh:
        text = fh.read()
    lines = text.split("\n")
    ok = True

    # --- shape of the row vs the header -------------------------------------
    header = [l for l in lines if l.lstrip().startswith(args.header_prefix)]
    hcols = len(header[0].split("|")) - 2 if header else None
    row = lines[args.row - 1]
    rcols = len(row.split("|")) - 2
    print(f"header cols          = {hcols}")
    print(f"row {args.row} prefix       = {row[:12]!r}")
    print(f"row {args.row} cols         = {rcols}")
    if row.startswith("||"):
        print("  FAIL: row starts with '||' (extra leading pipe -> columns shifted)")
        ok = False
    if hcols is not None and rcols != hcols:
        print(f"  FAIL: row cols {rcols} != header cols {hcols}")
        ok = False

    # --- global malformed-row sweep -----------------------------------------
    bad = sum(1 for l in lines if l.startswith("||"))
    print(f"malformed '^||' rows = {bad}")
    if bad:
        print("  FAIL: malformed row(s) still present")
        ok = False

    # --- does the CONSUMER still see it? ------------------------------------
    if args.consumer:
        mod = load_module(args.consumer)
        name, fn = find_parser(mod, args.func)
        if fn is None:
            print("  FAIL: no row-parser found in consumer (pass --func <name>)")
            ok = False
        else:
            print(f"consumer parser      = {name}{inspect.signature(fn)}")
            rows, err = None, None
            for call_args in ((lines,), (args.file,),
                              (lines, getattr(mod, "NCOL", 9))):
                try:
                    rows = fn(*call_args)
                    break
                except Exception as exc:  # wrong signature guess, or a real parse error
                    err = exc
            if not rows:
                print(f"  FAIL: parser returned nothing "
                      f"({type(err).__name__}: {err})")
                ok = False
            else:
                ids = [cells[0] for _, cells in rows]
                print(f"consumer parsed {len(rows)} rows, ids = {ids}")
                if args.expect_id and args.expect_id not in ids:
                    print(f"  FAIL: '{args.expect_id}' is NOT visible to the consumer")
                    ok = False

    print("=> " + ("PASS" if ok else "FAIL"))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
