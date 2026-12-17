#!/usr/bin/env python3
"""Write a plain SKY130 HD mapping Liberty from a .lib or .lib.gz input."""

import argparse
import gzip
from pathlib import Path
import re

# Recognize a cell header before its quoted name or opening brace. Ignore
# braces inside strings and comments, including multiline comments/strings.
TOKENS = re.compile(
    r'(?P<cell>^[ \t]*cell\s*\(\s*"(?P<name>[^"\n]+)"\s*\)\s*\{)'
    r'|"(?:\\[\s\S]|[^"\\])*"|/\*[\s\S]*?\*/|//[^\n]*'
    r'|(?P<open>\{)|(?P<close>\})',
    re.MULTILINE,
)


def filter_library(source, destination):
    open_source = gzip.open if source.suffix == ".gz" else open
    with open_source(source, "rt", encoding="utf-8") as stream:
        text = stream.read()

    depth = total = 0
    skip_start = None
    excluded = []
    for token in TOKENS.finditer(text):
        if token.group("cell") and depth == 1:
            total += 1
            name = token.group("name")
            if "lpflow" in name or "probe" in name:
                skip_start = token.start()
        if token.group("cell") or token.group("open"):
            depth += 1
        elif token.group("close"):
            depth -= 1
            if depth < 0:
                raise ValueError("unbalanced Liberty braces")
            if depth == 1 and skip_start is not None:
                excluded.append((skip_start, token.end()))
                skip_start = None

    if depth:
        raise ValueError("unbalanced Liberty braces")
    if total == len(excluded):
        raise ValueError("no usable cell groups found in the Liberty input")

    with destination.open("x", encoding="utf-8") as stream:
        start = 0
        for first, last in excluded:
            stream.write(text[start:first])
            start = last
        stream.write(text[start:])
    print(f"Liberty cells: {total} -> {total - len(excluded)} ({len(excluded)} excluded)")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("destination", type=Path, help="new plain Liberty file")
    args = parser.parse_args()
    try:
        filter_library(args.source, args.destination)
    except (OSError, EOFError, ValueError) as error:
        parser.exit(1, f"{parser.prog}: {error}\n")


if __name__ == "__main__":
    main()
